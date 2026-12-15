#include "CommandHandler.hpp"
#include "Server.hpp"
#include "Client.hpp"
#include "Channel.hpp"
#include "Message.hpp"
#include <iostream>
#include <sstream>

namespace {
std::vector<std::string> splitComma(const std::string& str) {
	std::vector<std::string> result;
	std::string::size_type start = 0;
	while (true) {
		std::string::size_type pos = str.find(',', start);
		if (pos == std::string::npos) {
			result.push_back(str.substr(start));
			break;
		}
		result.push_back(str.substr(start, pos - start));
		start = pos + 1;
	}
	return result;
}
}

// JOIN <channel>{,<channel>} [<key>{,<key>}]  (RFC 1459 section 4.2.1)
void CommandHandler::handleJoin(Client* client, const Message& msg) {
	// Check parameters
	const std::vector<std::string>& params = msg.getParams();
	if (params.empty() || params[0].empty()) {
		_server->sendToClient(client, createReply(ERR::NEEDMOREPARAMS, client->getNickname(), "JOIN :Not enough parameters"));
		return;
	}

	std::vector<std::string> channels = splitComma(params[0]);
	std::vector<std::string> keys;
	if (params.size() > 1)
		keys = splitComma(params[1]);

	for (size_t i = 0; i < channels.size(); ++i)
		joinChannel(client, channels[i], i < keys.size() ? keys[i] : "");
}

void CommandHandler::joinChannel(Client* client, const std::string& name, const std::string& key) {
	// Validate channel name
	if (!isValidChannelName(name)) {
		_server->sendToClient(client, createReply(ERR::NOSUCHCHANNEL, client->getNickname(), name + " :No such channel"));
		return;
	}

	// Get or create channel
	Channel* channel = _server->getChannel(name);
	bool isNewChannel = (channel == NULL);

	if (isNewChannel) {
		try {
			channel = _server->createChannel(name);
		} catch (const std::exception& e) {
			std::cerr << "Error: Failed to create channel (memory allocation failed): " << e.what() << std::endl;
			return;
		}
	}

	if (!channel)
		return;

	const std::string& channelName = channel->getName();
	// Check if already in channel
	if (channel->isMember(client))
		return;

	// Check invite-only
	if (channel->isInviteOnly() && !channel->isInvited(client->getNickname())) {
		_server->sendToClient(client, createReply(ERR::INVITEONLYCHAN, client->getNickname(), channelName + " :Cannot join channel (+i)"));
		return;
	}

	// Check user limit
	if (channel->getUserLimit() > 0 && channel->getMemberCount() >= channel->getUserLimit()) {
		_server->sendToClient(client, createReply(ERR::CHANNELISFULL, client->getNickname(), channelName + " :Cannot join channel (+l)"));
		return;
	}

	// Check key
	if (!channel->getKey().empty() && channel->getKey() != key) {
		_server->sendToClient(client, createReply(ERR::BADCHANNELKEY, client->getNickname(), channelName + " :Cannot join channel (+k)"));
		return;
	}

	// Add to channel
	channel->addMember(client);

	// If new channel, make client operator
	if (isNewChannel)
		channel->addOperator(client);

	// Remove from invite list
	if (channel->isInvited(client->getNickname()))
		channel->removeInvite(client->getNickname());

	// Send JOIN message to all members including sender
	std::string joinMsg = ":" + client->getPrefix() + " JOIN " + channelName + "\r\n";
	channel->broadcast(joinMsg, NULL);

	// Send topic
	if (channel->getTopic().empty()) {
		_server->sendToClient(client, createReply(RPL::NOTOPIC, client->getNickname(), channelName + " :No topic is set"));
	} else {
		_server->sendToClient(client, createReply(RPL::TOPIC, client->getNickname(), channelName + " :" + channel->getTopic()));
	}

	// Send names list
	std::string memberList = channel->getMemberList();
	_server->sendToClient(client, createReply(RPL::NAMREPLY, client->getNickname(), "= " + channelName + " :" + memberList));
	_server->sendToClient(client, createReply(RPL::ENDOFNAMES, client->getNickname(), channelName + " :End of /NAMES list"));
}

void CommandHandler::handlePart(Client* client, const Message& msg) {
	// Check parameters
	const std::vector<std::string>& params = msg.getParams();
	if (params.empty() || params[0].empty()) {
		_server->sendToClient(client, createReply(ERR::NEEDMOREPARAMS, client->getNickname(), "PART :Not enough parameters"));
		return;
	}

	const std::string& reason = (params.size() < 2 || params[1].empty()) ? client->getNickname() : params[1];
	const std::vector<std::string> channels = splitComma(params[0]);
	for (size_t i = 0; i < channels.size(); ++i)
		partChannel(client, channels[i], reason);
}

void CommandHandler::partChannel(Client* client, const std::string& name, const std::string& reason) {
	Channel* channel = _server->getChannel(name);
	if (!channel) {
		_server->sendToClient(client, createReply(ERR::NOSUCHCHANNEL, client->getNickname(), name + " :No such channel"));
		return;
	}

	const std::string& channelName = channel->getName();
	// Check if in channel
	if (!channel->isMember(client)) {
		_server->sendToClient(client, createReply(ERR::NOTONCHANNEL, client->getNickname(), channelName + " :You're not on that channel"));
		return;
	}

	// Send PART message to all members including sender
	std::string partMsg = ":" + client->getPrefix() + " PART " + channelName + " :" + reason + "\r\n";
	channel->broadcast(partMsg, NULL);

	// Remove from channel
	channel->removeMember(client);

	// Delete channel if empty
	if (channel->getMemberCount() == 0)
		_server->removeChannel(name);
}
