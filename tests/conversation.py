"""Run a conversation on the loopback-only build from the repository root."""
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager


@contextmanager
def local_server():
    host = "127.0.0.1"
    with socket.socket() as probe:
        probe.bind((host, 0))
        port = str(probe.getsockname()[1])
    os.environ.update(IRC_HOST=host, IRC_PORT=port, IRC_PASSWORD="local-test")
    with tempfile.TemporaryFile() as log, subprocess.Popen(
            ["./objs/ircserv-local.out", port, "local-test"], stdout=log) as server:
        try:
            # A pipe can block both on a partial line and on a full log buffer.
            ready = ("IRC Server started on port " + port + "\n").encode()
            deadline = time.monotonic() + 5
            while os.pread(log.fileno(), len(ready), 0) != ready:
                if server.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Local IRC server did not become ready")
                time.sleep(0.02)
            yield
        finally:
            server.send_signal(signal.SIGINT)
            try:
                server.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                raise
            if server.returncode:
                raise RuntimeError("Server exited with status %d" % server.returncode)


class Conversation(unittest.TestCase):
    def connect(self, nick):
        client = irc.IRCClient(nick)
        self.addCleanup(client.close)
        self.assertTrue(client.connect() and client.register())
        return client

    def expect(self, client, text):
        line = irc.wait_for(client, text, timeout=2)
        self.assertIsNotNone(line, text)
        return line

    def test_channel_case(self):
        alice = self.connect("alice")
        bob = self.connect("bob")
        alice.send("JOIN #Study")
        self.expect(alice, " 366 ")
        bob.send("JOIN #study")
        self.expect(bob, " 366 ")
        bob.send("PRIVMSG #STUDY :ready to learn")
        self.expect(alice, " PRIVMSG #Study :ready to learn")
        bob.send("NOTICE #Study :back soon")
        self.expect(alice, " NOTICE #Study :back soon")

    def test_operator_spelling(self):
        host = self.connect("lecturer")
        guest = self.connect("learner")
        host.send("JOIN #Seminar")
        self.expect(host, " 366 lecturer #Seminar ")
        host.send("TOPIC #SEMINAR :week one")
        self.expect(host, " TOPIC #Seminar :week one")
        host.send("MODE #seminar +i")
        self.expect(host, " MODE #Seminar +i")
        host.send("INVITE learner #sEmInAr")
        self.expect(guest, " INVITE learner #Seminar")
        guest.send("JOIN #seminar")
        self.expect(guest, " 366 learner #Seminar ")
        host.send("KICK #SEMINAR learner :done")
        self.expect(guest, " KICK #Seminar learner :done")

    def test_leave_multiple_rooms(self):
        user = self.connect("student")
        user.send("JOIN #red,#blue")
        self.expect(user, " 366 student #blue ")
        user.send("PART #RED,#missing,#blue :class finished")
        self.expect(user, " PART #red :class finished")
        self.expect(user, " 403 student #missing ")
        self.expect(user, " PART #blue :class finished")
        user.send("JOIN #RED")
        self.expect(user, " 353 student = #RED :@student")

    def test_disconnect_clears_pending_invitation(self):
        host = self.connect("host")
        guest = self.connect("guest")
        host.send("JOIN #hall,#class")
        self.expect(host, " 366 host #class ")
        guest.send("JOIN #hall")
        self.expect(guest, " 366 ")
        host.send("MODE #class +i")
        host.send("INVITE guest #class")
        self.expect(guest, " INVITE guest #class")
        guest.close()
        self.expect(host, " QUIT :Test ended")
        guest = self.connect("guest")
        guest.send("JOIN #class")
        self.expect(guest, " 473 guest #class ")

    def test_burst_of_replies_to_reading_client(self):
        reader = self.connect("reader")
        reader.send("JOIN #burst")
        self.expect(reader, " 366 ")
        reader.send("TOPIC #burst :" + "t" * 4000)
        self.expect(reader, " TOPIC #burst ")
        # One small write queues about 40 KB of replies in a single poll cycle.
        reader.send("\r\n".join(["TOPIC #burst"] * 10))
        for _ in range(10):
            self.expect(reader, " 332 ")

    def test_client_that_never_reads_is_disconnected(self):
        watcher = self.connect("watcher")
        watcher.send("JOIN #slow")
        self.expect(watcher, " 366 ")
        sleeper = irc.IRCClient("sleeper")
        self.addCleanup(sleeper.close)
        self.assertTrue(sleeper.connect(rcvbuf=4096) and sleeper.register())
        sleeper.send("JOIN #slow")
        self.expect(watcher, " JOIN #slow")
        watcher.send("TOPIC #slow :" + "t" * 4000)
        self.expect(watcher, " TOPIC #slow ")
        # About 16 MB of replies: more than the kernel buffers can absorb.
        try:
            for _ in range(100):
                sleeper.sock.sendall(b"TOPIC #slow\r\n" * 40)
        except OSError:
            pass  # The server may close the connection before the last write.
        self.expect(watcher, " QUIT :Send buffer exceeded")

    def test_unregistered_client_is_not_a_target(self):
        ghost = irc.IRCClient("ghost")
        self.addCleanup(ghost.close)
        self.assertTrue(ghost.connect())
        ghost.send("NICK ghost")
        ghost.send("PING ready")
        self.expect(ghost, " PONG ")
        host = self.connect("host")
        host.send("JOIN #private")
        self.expect(host, " 366 ")
        host.send("PRIVMSG ghost :secret")
        self.expect(host, " 401 host ghost ")
        host.send("INVITE ghost #private")
        self.expect(host, " 401 host ghost ")
        host.send("NOTICE ghost :secret")
        host.send("PING noticed")
        self.expect(host, " PONG ")
        ghost.send("PING done")
        self.assertIn(" PONG ", (ghost.receive() or [""])[0])

    def test_commands_sent_before_close_are_processed(self):
        reader = self.connect("reader")
        sender = self.connect("sender")
        for client in (reader, sender):
            client.send("JOIN #last")
            self.expect(client, " 366 ")
        sender.send("\r\n".join("PRIVMSG #last :msg%03d" % i for i in range(100)))
        sender.sock.close()
        sender.connected = False
        for i in range(100):
            self.expect(reader, " PRIVMSG #last :msg%03d" % i)
        self.expect(reader, " QUIT :Connection closed")

    def test_quit_flushes_pending_replies(self):
        host = self.connect("host")
        host.send("JOIN #bye")
        self.expect(host, " 366 ")
        guest = irc.IRCClient("guest")
        self.addCleanup(guest.close)
        self.assertTrue(guest.connect())
        guest.send("\r\n".join([
            "PASS " + irc.PASSWORD, "NICK guest", "USER guest 0 * :Guest",
            "JOIN #bye", "QUIT :done", "PRIVMSG #bye :after quit"]))
        self.expect(guest, " 001 guest ")
        self.expect(guest, " 366 guest #bye ")
        self.assertIsNone(guest.receive(), "connection must be closed after QUIT")
        self.expect(host, " JOIN #bye")
        self.assertIn(" QUIT :done", irc.wait_for(host, ":guest!") or "")

    def stalled_client(self, nick, watcher, pings):
        """Send PINGs without reading any reply, one at a time. Return the
        client and how many PINGs the server handled before dropping it."""
        client = irc.IRCClient(nick)
        self.addCleanup(client.close)
        self.assertTrue(client.connect(rcvbuf=4096) and client.register())
        for done in range(pings):
            try:
                client.sock.sendall(b"PING :" + b"p" * 1000 + b"\r\nPRIVMSG "
                                    + watcher.nickname.encode() + b" :step\r\n")
            except OSError:
                return client, done
            if irc.wait_for(watcher, " :step", timeout=2) is None:
                return client, done
        return client, pings

    def test_quit_completes_when_client_is_not_reading(self):
        watcher = self.connect("watcher")
        # Find how many unread replies this system takes before the server
        # drops the client, then stop a little short of that: the socket is
        # full, but the backlog is still under the limit.
        probe, limit = self.stalled_client("probe", watcher, 20000)
        self.assertLess(limit, 20000, "the server never dropped the client")
        probe.close()
        watcher.send("JOIN #stall")
        self.expect(watcher, " 366 ")
        for margin in (8, 4, 12):
            pings = limit - margin
            client, done = self.stalled_client("stalled", watcher, pings)
            if done < pings:
                client.close()
                continue
            client.send("JOIN #stall\r\nQUIT :bye")
            self.expect(watcher, ":stalled!user@127.0.0.1 JOIN #stall")
            self.expect(watcher, ":stalled!user@127.0.0.1 QUIT :bye")
            self.connect("stalled").close()  # The nickname is free again.
            received = b""
            client.sock.settimeout(2)
            while True:
                data = client.sock.recv(65536)
                if not data:
                    break
                received += data
            client.sock.close()
            client.connected = False
            if received.count(b" PONG ") < pings:
                return  # Some replies never fitted: the socket was full.
        self.fail("could not fill the client's socket below the limit")

    def test_user_limit_is_announced_as_stored(self):
        host = self.connect("host")
        host.send("JOIN #limit")
        self.expect(host, " 366 ")
        for rejected in ("99999999999999999999", "5abc", "abc", "0", "-1"):
            host.send("MODE #limit +l " + rejected)
            self.expect(host, " 461 host MODE :Limit must be positive")
        host.send("MODE #limit")
        self.assertTrue(self.expect(host, " 324 ").endswith(" +t"))
        for requested, stored in (("007", "7"), ("4294967297", "4294967297")):
            host.send("MODE #limit +l " + requested)
            self.assertTrue(self.expect(host, " MODE ").endswith(" +l " + stored))
            host.send("MODE #limit")
            self.assertTrue(self.expect(host, " 324 ").endswith("l " + stored))
        guest = self.connect("guest")
        guest.send("JOIN #limit")
        self.expect(guest, " 366 ")


if __name__ == "__main__":
    with local_server():
        if sys.argv[1:] == ["--evaluation"]:
            subprocess.run([sys.executable, "-B", "tests/reproduce_evaluation.py"],
                           check=True, timeout=300)
        else:
            import reproduce_evaluation as irc
            unittest.main(verbosity=2)
