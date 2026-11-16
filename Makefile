.PHONY: all build clean install uninstall run check

PREFIX ?= /usr/local
DESTDIR ?=
OUTPUT ?= build/GnuChanSound

all: build

build run check clean:
	PREFIX="$(PREFIX)" DESTDIR="$(DESTDIR)" OUTPUT="$(OUTPUT)" python3 makefile.py $@

install uninstall:
	PREFIX="$(PREFIX)" DESTDIR="$(DESTDIR)" OUTPUT="$(OUTPUT)" python3 makefile.py $@
