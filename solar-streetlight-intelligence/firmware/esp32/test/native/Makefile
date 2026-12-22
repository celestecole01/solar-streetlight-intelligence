CC ?= gcc
CFLAGS = -std=c99 -Wall -Wextra -Wpedantic -Werror -O1 -g -fsanitize=address,undefined -I../../lib/ssi_core
SRC = test_core.c ../../lib/ssi_core/ssi_core.c ../../lib/ssi_core/ssi_sha256.c

test_core: $(SRC)
	$(CC) $(CFLAGS) $(SRC) -lm -o $@

test: test_core
	./test_core

clean:
	rm -f test_core
