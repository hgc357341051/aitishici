BIN_AMD64 := package/app/server/prompt-enhancer-amd64
BIN_ARM64 := package/app/server/prompt-enhancer-arm64
DEV_DATA_DIR ?= .dev-data

.PHONY: build-amd64 build-arm64 build package dev test

# 静态二进制：CGO_ENABLED=0 不可省略，fnOS 无 Go 运行时且无保证的 libc 版本。
# 单包双架构（ADR-0008）：两个架构的二进制都进同一个包，manifest platform=all，
# cmd/main 启动时按 TRIM_SYS_ARCH / uname -m 选择。
build-amd64:
	cd server && CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o ../$(BIN_AMD64) ./cmd/prompt-enhancer

build-arm64:
	cd server && CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags="-s -w" -o ../$(BIN_ARM64) ./cmd/prompt-enhancer

build: build-amd64 build-arm64

package: build
	mkdir -p dist package/app/www
	rm -rf package/app/www && mkdir -p package/app/www
	cp -R web/dist/. package/app/www/
	rm -f package/app/www/diag.html
	chmod 755 package/cmd/* $(BIN_AMD64) $(BIN_ARM64)
	cd package && fnpack build --nosign
	mkdir -p dist && mv package/*.fpk dist/

dev:
	mkdir -p $(DEV_DATA_DIR)
	cd server && PORT=8080 DEV_UID=1000 TRIM_DATA_SHARE_PATHS="../$(DEV_DATA_DIR)" \
	TRIM_SYS_MACHINE_ID=local-dev-machine go run ./cmd/prompt-enhancer

test:
	cd server && go vet ./... && go test ./...
