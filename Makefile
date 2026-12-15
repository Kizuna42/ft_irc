NAME = ircserv

CXX = c++
CXXFLAGS = -Wall -Wextra -Werror -std=c++98 -I./includes
DEPFLAGS = -MMD -MP

SRCS_DIR = srcs
OBJS_DIR = objs

SRCS = $(SRCS_DIR)/main.cpp \
       $(SRCS_DIR)/Server.cpp \
       $(SRCS_DIR)/Client.cpp \
       $(SRCS_DIR)/Channel.cpp \
       $(SRCS_DIR)/CommandHandler.cpp \
       $(SRCS_DIR)/Message.cpp \
       $(SRCS_DIR)/commands/auth.cpp \
       $(SRCS_DIR)/commands/channel.cpp \
       $(SRCS_DIR)/commands/message.cpp \
       $(SRCS_DIR)/commands/operator.cpp

OBJS = $(SRCS:$(SRCS_DIR)/%.cpp=$(OBJS_DIR)/%.o)
DEPS = $(OBJS:.o=.d)

all: $(NAME)

$(NAME): $(OBJS)
	$(CXX) $(CXXFLAGS) $(OBJS) -o $(NAME)
	@echo "✓ $(NAME) compiled successfully"

$(OBJS_DIR)/%.o: $(SRCS_DIR)/%.cpp
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) $(DEPFLAGS) -c $< -o $@

clean:
	@rm -rf $(OBJS_DIR)
	@echo "✓ Object files removed"

fclean: clean
	@rm -f $(NAME)
	@echo "✓ $(NAME) removed"

re: fclean
	$(MAKE) all

# Keep the test listener and its object separate from the normal server.
$(OBJS_DIR)/Server.local.o: $(SRCS_DIR)/Server.cpp
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) $(DEPFLAGS) -DIRC_LOOPBACK_ONLY -c $< -o $@

$(OBJS_DIR)/ircserv-local.out: $(filter-out $(OBJS_DIR)/Server.o,$(OBJS)) $(OBJS_DIR)/Server.local.o
	$(CXX) $(CXXFLAGS) $^ -o $@

test: $(OBJS_DIR)/ircserv-local.out
	python3 -B tests/conversation.py

test-full: test
	python3 -B tests/conversation.py --evaluation

.PHONY: all clean fclean re test test-full

-include $(DEPS) $(OBJS_DIR)/Server.local.d
