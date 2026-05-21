.PHONY: build test lint install clean

build:
	go build -o bin/youtube-scraper-pp-cli ./cmd/youtube-scraper-pp-cli

test:
	go test ./...

lint:
	golangci-lint run

install:
	go install ./cmd/youtube-scraper-pp-cli

clean:
	rm -rf bin/

build-mcp:
	go build -o bin/youtube-scraper-pp-mcp ./cmd/youtube-scraper-pp-mcp

install-mcp:
	go install ./cmd/youtube-scraper-pp-mcp

build-all: build build-mcp
