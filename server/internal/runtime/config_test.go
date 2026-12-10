package runtime

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestFirstDataPath(t *testing.T) {
	cases := []struct {
		name string
		in   string
		want string
	}{
		{"linux single", "/vol1/@appdata/prompt-enhancer", "/vol1/@appdata/prompt-enhancer"},
		{"linux multi", "/vol1/a:/vol2/b", "/vol1/a"},
		{"windows drive absolute", "D:/xiaohu/po/.dev-data", "D:/xiaohu/po/.dev-data"},
		{"windows drive multi", "D:/data1:E:/data2", "D:/data1"},
		{"windows backslash", `D:\data\app`, `D:\data\app`},
		{"relative path", "../.dev-data", "../.dev-data"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if got := firstDataPath(tc.in); got != tc.want {
				t.Fatalf("firstDataPath(%q) = %q, want %q", tc.in, got, tc.want)
			}
		})
	}
}

func TestResolveWindowsDataDir(t *testing.T) {
	t.Setenv("TRIM_DATA_SHARE_PATHS", "D:/xiaohu/po/.dev-data")
	t.Setenv("TRIM_SYS_MACHINE_ID", "local-dev-machine")
	t.Setenv("PORT", "8080")
	t.Setenv("DEV_UID", "1000")
	for _, k := range []string{"SOCKET_PATH", "GATEWAY_PREFIX", "TRIM_TEMP_LOGFILE"} {
		_ = os.Unsetenv(k)
	}
	r, err := Resolve()
	if err != nil {
		t.Fatalf("Resolve() error = %v", err)
	}
	if r.DataDir != "D:/xiaohu/po/.dev-data" {
		t.Fatalf("DataDir = %q, want full windows path", r.DataDir)
	}
	if !r.IsLocalDev() {
		t.Fatal("PORT set should be local dev")
	}
}

func TestResolveRejectsMissingMachineID(t *testing.T) {
	t.Setenv("TRIM_DATA_SHARE_PATHS", "/vol1/appdata")
	_ = os.Unsetenv("TRIM_SYS_MACHINE_ID")
	_ = os.Unsetenv("PORT")
	_ = os.Unsetenv("SOCKET_PATH")
	if _, err := Resolve(); err == nil {
		t.Fatal("missing TRIM_SYS_MACHINE_ID must fail loudly, never fall back to plaintext")
	}
}

// baseWebDirEnv 给出最小必填项并清空所有与 WebDir / 监听相关的变量，
// 避免用例之间或宿主机环境互相污染。
func baseWebDirEnv(t *testing.T) {
	t.Helper()
	t.Setenv("TRIM_DATA_SHARE_PATHS", t.TempDir())
	t.Setenv("TRIM_SYS_MACHINE_ID", "unit-machine")
	for _, k := range []string{
		"WWW_DIR", "TRIM_APPDEST", "PORT", "DEV_UID",
		"GATEWAY_PREFIX", "TRIM_TEMP_LOGFILE", "SOCKET_PATH",
	} {
		t.Setenv(k, "")
	}
}

func TestResolveWebDirWWWDirPriority(t *testing.T) {
	baseWebDirEnv(t)
	www := t.TempDir()
	dest := t.TempDir()
	t.Setenv("WWW_DIR", www)
	t.Setenv("TRIM_APPDEST", dest)
	t.Setenv("SOCKET_PATH", filepath.Join(dest, "app.sock"))
	r, err := Resolve()
	if err != nil {
		t.Fatalf("Resolve() error = %v", err)
	}
	if r.WebDir != www {
		t.Fatalf("WebDir = %q, want WWW_DIR %q（显式注入应优先）", r.WebDir, www)
	}
}

func TestResolveWebDirFallsBackToAppDest(t *testing.T) {
	baseWebDirEnv(t)
	dest := t.TempDir()
	t.Setenv("TRIM_APPDEST", dest)
	t.Setenv("SOCKET_PATH", filepath.Join(dest, "app.sock"))
	r, err := Resolve()
	if err != nil {
		t.Fatalf("Resolve() error = %v", err)
	}
	want := filepath.Join(dest, "www")
	if r.WebDir != want {
		t.Fatalf("WebDir = %q, want TRIM_APPDEST/www = %q", r.WebDir, want)
	}
}

func TestResolveDevAllowsEmptyWebDir(t *testing.T) {
	baseWebDirEnv(t)
	t.Setenv("PORT", "8080")
	r, err := Resolve()
	if err != nil {
		t.Fatalf("dev 模式应允许 WebDir 为空，Resolve() error = %v", err)
	}
	if !r.IsLocalDev() {
		t.Fatal("PORT 非空应判定为本地 dev")
	}
	if r.WebDir != "" {
		t.Fatalf("dev 模式 WebDir 应为空，实际 %q", r.WebDir)
	}
}

func TestResolveNonDevRejectsMissingWebDir(t *testing.T) {
	baseWebDirEnv(t)
	logFile := filepath.Join(t.TempDir(), "start.log")
	t.Setenv("TRIM_TEMP_LOGFILE", logFile)
	t.Setenv("SOCKET_PATH", filepath.Join(t.TempDir(), "app.sock"))
	_, err := Resolve()
	if err == nil {
		t.Fatal("非 dev 且 WWW_DIR / TRIM_APPDEST 均缺失时必须启动即失败")
	}
	if !strings.Contains(err.Error(), "WWW_DIR") {
		t.Fatalf("错误信息应指名 WWW_DIR，实际 %q", err.Error())
	}
	// runCLI 拿到该 error 后走 ReportStartupFailure；验证原因确实落到 TRIM_TEMP_LOGFILE。
	if err := ReportStartupFailure(logFile, err); err != nil {
		t.Fatalf("ReportStartupFailure error = %v", err)
	}
	data, readErr := os.ReadFile(logFile)
	if readErr != nil || !strings.Contains(string(data), "WWW_DIR") {
		t.Fatalf("TRIM_TEMP_LOGFILE 未记录静态目录缺失原因: readErr=%v body=%q", readErr, string(data))
	}
}

func TestResolveRejectsRelativeWebDir(t *testing.T) {
	baseWebDirEnv(t)
	t.Setenv("WWW_DIR", "www")
	t.Setenv("PORT", "8080")
	if _, err := Resolve(); err == nil {
		t.Fatal("WebDir 为相对路径时必须拒绝，防止暴露进程工作目录")
	}
}

func TestResolveWebDirWindowsDriveNotTruncated(t *testing.T) {
	baseWebDirEnv(t)
	const www = "D:/xiaohu/po/app/www"
	t.Setenv("WWW_DIR", www)
	t.Setenv("TRIM_APPDEST", "D:/xiaohu/po")
	t.Setenv("SOCKET_PATH", "D:/xiaohu/po/app.sock")
	r, err := Resolve()
	if err != nil {
		t.Fatalf("Resolve() error = %v", err)
	}
	if r.WebDir != www {
		t.Fatalf("WebDir = %q，Windows 盘符被误截，want %q", r.WebDir, www)
	}
}

func TestIsAbsPath(t *testing.T) {
	cases := []struct {
		in   string
		want bool
	}{
		{"/vol1/app/www", true},
		{"D:/xiaohu/po/app/www", true},
		{`D:\xiaohu\po\app\www`, true},
		{"www", false},
		{"./www", false},
		{"", false},
	}
	for _, tc := range cases {
		if got := isAbsPath(tc.in); got != tc.want {
			t.Errorf("isAbsPath(%q) = %v, want %v", tc.in, got, tc.want)
		}
	}
}
