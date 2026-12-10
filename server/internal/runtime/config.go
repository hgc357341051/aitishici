// Package runtime 在启动时一次性解析环境配置，缺项大声失败。
package runtime

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

// Runtime 是已解析、可直接使用的运行配置。
type Runtime struct {
	DataDir       string
	SocketPath    string
	GatewayPrefix string
	MachineID     string
	LogFile       string
	Port          string
	DevUID        string
	WebDir        string
}

// IsLocalDev 仅在显式设置 PORT 时为 true；DEV_UID 不允许进入打包环境。
func (r Runtime) IsLocalDev() bool { return r.Port != "" }

// DevIdentity 返回本地开发模拟 uid；非本地开发恒为空。
func (r Runtime) DevIdentity() string {
	if r.IsLocalDev() {
		return r.DevUID
	}
	return ""
}

// Resolve 解析必填环境变量。配置错误在启动阶段暴露，不拖到第一次请求。
func Resolve() (Runtime, error) {
	var r Runtime
	data := strings.TrimSpace(os.Getenv("TRIM_DATA_SHARE_PATHS"))
	if data == "" {
		return r, errors.New("TRIM_DATA_SHARE_PATHS 缺失：需要 data-share 路径作为 DATA_DIR")
	}
	first := firstDataPath(data)
	r.DataDir = strings.TrimSpace(first)
	if r.DataDir == "" {
		return r, errors.New("TRIM_DATA_SHARE_PATHS 第一段为空：DATA_DIR 无效")
	}
	machine := strings.TrimSpace(os.Getenv("TRIM_SYS_MACHINE_ID"))
	if machine == "" {
		return r, errors.New("TRIM_SYS_MACHINE_ID 缺失：密钥派生依赖机器 ID，禁止回落明文存储")
	}
	r.MachineID = machine
	r.LogFile = strings.TrimSpace(os.Getenv("TRIM_TEMP_LOGFILE"))
	r.GatewayPrefix = strings.TrimSpace(os.Getenv("GATEWAY_PREFIX"))
	if r.GatewayPrefix == "" {
		r.GatewayPrefix = "/app/prompt-enhancer"
	}
	r.Port = strings.TrimSpace(os.Getenv("PORT"))
	r.DevUID = strings.TrimSpace(os.Getenv("DEV_UID"))

	// WebDir 优先用 cmd/main 显式注入的 WWW_DIR，回落 TRIM_APPDEST/www。
	// 只有 TRIM_APPDEST 非空时才拼接，避免 TRIM_APPDEST 缺失时拼出相对 "www"。
	r.WebDir = strings.TrimSpace(os.Getenv("WWW_DIR"))
	if r.WebDir == "" {
		if dest := strings.TrimSpace(os.Getenv("TRIM_APPDEST")); dest != "" {
			r.WebDir = filepath.Join(dest, "www")
		}
	}
	if r.WebDir != "" && !isAbsPath(r.WebDir) {
		return r, fmt.Errorf("WebDir 必须是绝对路径：%q（检查 WWW_DIR / TRIM_APPDEST）", r.WebDir)
	}
	// 本地 dev 由 Vite 托管静态资源，允许 WebDir 为空；生产走 Unix Socket，
	// 缺静态目录会白屏，必须启动即失败，绝不静默。
	if r.WebDir == "" && r.Port == "" {
		return r, errors.New("WWW_DIR 与 TRIM_APPDEST 均缺失：无法定位 app/www 静态目录，禁止静默启动")
	}

	r.SocketPath = strings.TrimSpace(os.Getenv("SOCKET_PATH"))
	if r.SocketPath == "" && r.Port == "" {
		return r, errors.New("SOCKET_PATH 缺失：cmd/main 必须注入 ${TRIM_APPDEST}/app.sock")
	}
	if r.Port != "" && !validPort(r.Port) {
		return r, fmt.Errorf("PORT 非法：%q，期望 1-65535", r.Port)
	}
	return r, nil
}

// isAbsPath 判断 WebDir 是否为绝对路径。
// 生产在 Linux（/vol1/...），本地开发在 Windows（D:/...），两种风格都要认，
// 否则 TRIM_APPDEST 缺失时拼出的相对 "www" 会被误当成有效目录。
func isAbsPath(p string) bool {
	if filepath.IsAbs(p) || strings.HasPrefix(p, "/") {
		return true
	}
	return len(p) >= 3 && isAlpha(p[0]) && p[1] == ':' && (p[2] == '/' || p[2] == '\\')
}

// firstDataPath 取 TRIM_DATA_SHARE_PATHS 的第一段。
// fnOS 上该变量形如 "/vol1/a:/vol2/b"，以冒号分隔多段，取第一段。
// Windows 本地开发可能传入 "D:/..."，盘符后的冒号不是分隔符，
// 直接 Split(":") 会把 DataDir 截成 "D"，导致数据落到进程工作目录下。
func firstDataPath(s string) string {
	start := 0
	if len(s) >= 3 && isAlpha(s[0]) && s[1] == ':' && (s[2] == '/' || s[2] == '\\') {
		start = 2
	}
	if i := strings.IndexByte(s[start:], ':'); i >= 0 {
		return s[:start+i]
	}
	return s
}

func isAlpha(c byte) bool {
	return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
}

func validPort(s string) bool {
	if len(s) == 0 || len(s) > 5 {
		return false
	}
	n := 0
	for _, c := range s {
		if c < '0' || c > '9' {
			return false
		}
		n = n*10 + int(c-'0')
	}
	return n >= 1 && n <= 65535
}
