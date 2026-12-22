#include "CommandHandler.hpp"
#include "Server.hpp"
#include "Client.hpp"
#include "Channel.hpp"
#include "Message.hpp"

void CommandHandler::handlePrivmsg(Client* client, const Message& msg) {
	// Check parameters
	const std::vector<std::string>& params = msg.getParams();
	if (params.empty()) {
		_server->sendToClient(client, createReply(ERR::NORECIPIENT, client->getNickname(), ":No recipient given (PRIVMSG)"));
		return;
	}

	if (params.size() < 2 || params[1].empty()) {
		_server->sendToClient(client, createReply(ERR::NOTEXTTOSEND, client->getNickname(), ":No text to send"));
		return;
	}

	std::string target = params[0];
	std::string text = params[1];
	const std::string prefix = ":" + client->getPrefix() + " PRIVMSG ";

	// Check if target is a channel
	if (target[0] == '#' || target[0] == '&') {
		Channel* channel = _server->getChannel(target);
		if (!channel) {
			_server->sendToClient(client, createReply(ERR::NOSUCHCHANNEL, client->getNickname(), target + " :No such channel"));
			return;
		}

		if (!channel->isMember(client)) {
			_server->sendToClient(client, createReply(ERR::CANNOTSENDTOCHAN, client->getNickname(), target + " :Cannot send to channel"));
			return;
		}

		// Broadcast to all members except sender
		channel->broadcast(prefix + channel->getName() + " :" + text + "\r\n", client);
	}
	// Target is a user
	else {
		Client* targetClient = _server->getClientByNickname(target);
		if (!targetClient || !targetClient->isAuthenticated()) {
			_server->sendToClient(client, createReply(ERR::NOSUCHNICK, client->getNickname(), target + " :No such nick/channel"));
			return;
		}

		_server->sendToClient(targetClient, prefix + target + " :" + text + "\r\n");
	}
}

void CommandHandler::handleNotice(Client* client, const Message& msg) {
	// NOTICE is like PRIVMSG but doesn't send error replies
	const std::vector<std::string>& params = msg.getParams();
	if (params.size() < 2 || params[1].empty())
		return;

	std::string target = params[0];
	std::string text = params[1];
	const std::string prefix = ":" + client->getPrefix() + " NOTICE ";

	// Check if target is a channel
	if (target[0] == '#' || target[0] == '&') {
		Channel* channel = _server->getChannel(target);
		if (!channel || !channel->isMember(client))
			return;

		// Broadcast to all members except sender
		channel->broadcast(prefix + channel->getName() + " :" + text + "\r\n", client);
	}
	// Target is a user
	else {
		Client* targetClient = _server->getClientByNickname(target);
		if (!targetClient || !targetClient->isAuthenticated())
			return;

		_server->sendToClient(targetClient, prefix + target + " :" + text + "\r\n");
	}
}
