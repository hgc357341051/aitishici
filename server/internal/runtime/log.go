package runtime

import (
	"fmt"
	"os"
	"path/filepath"
	"time"
)

// ReportStartupFailure 把启动失败原因写到系统可见日志，再返回给调用方。
// 错误信息只含字段名与原因，不含任何密钥或请求内容。
func ReportStartupFailure(logFile string, err error) error {
	line := fmt.Sprintf("%s startup_failed: %v\n", time.Now().Format(time.RFC3339), err)
	fmt.Fprint(os.Stderr, line)
	if logFile == "" {
		return nil
	}
	if dir := filepath.Dir(logFile); dir != "." {
		_ = os.MkdirAll(dir, 0700)
	}
	f, openErr := os.OpenFile(logFile, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0600)
	if openErr != nil {
		return fmt.Errorf("写 TRIM_TEMP_LOGFILE 失败: %w", openErr)
	}
	defer f.Close()
	if _, writeErr := f.WriteString(line); writeErr != nil {
		return fmt.Errorf("写 TRIM_TEMP_LOGFILE 失败: %w", writeErr)
	}
	return nil
}
