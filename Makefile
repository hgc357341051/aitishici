BINARY := package/app/server/prompt-enhancer
DEV_DATA_DIR ?= .dev-data

.PHONY: build-x86 build-arm package dev test

# 静态二进制：CGO_ENABLED=0 不可省略，fnOS 无 Go 运行时且无保证的 libc 版本。
build-x86:
	cd server && CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o ../$(BINARY) ./cmd/prompt-enhancer

build-arm:
	cd server && CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags="-s -w" -o ../$(BINARY) ./cmd/prompt-enhancer

# x86 包：manifest platform=x86；arm 包需先把 manifest 的 platform 改为 arm 再打包。
package: build-x86
	mkdir -p dist package/app/www
	cp -R web/dist/. package/app/www/
	cd package && fnpack build --nosign
	mkdir -p dist && mv package/*.fpk dist/

dev:
	mkdir -p $(DEV_DATA_DIR)
	cd server && PORT=8080 DEV_UID=1000 TRIM_DATA_SHARE_PATHS="../$(DEV_DATA_DIR)" \
	TRIM_SYS_MACHINE_ID=local-dev-machine go run ./cmd/prompt-enhancer

test:
	cd server && go vet ./... && go test ./...
