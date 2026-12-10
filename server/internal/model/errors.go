package model

import "errors"

// 错误码与 API.md / SPEC §6.4 一一对应。
const (
	CodeBadRequest      = 40001
	CodeUnauthorized    = 40102
	CodeNotFound        = 40401
	CodeConflict        = 40901
	CodeSceneConflict   = 40902
	CodeTooLarge        = 41301
	CodeUpstream        = 42201
	CodeAuth            = 42202
	CodeRateLimit       = 42203
	CodeInvalidResp     = 42204
	CodeNoModel         = 42205
	CodeDecrypt         = 42206
	CodeUnsupported     = 42207
	CodeInvalidRules    = 42208
	CodeGenerateInvalid = 42209
	CodeTimeout         = 50401
	CodeInternal        = 50001
)

// AppError 是业务层唯一的失败表示，不携带 HTTP 对象。
type AppError struct {
	Code    int
	Message string
}

func (e *AppError) Error() string { return e.Message }

// NewError 构造业务错误；message 必须是可安全展示给用户的摘要。
func NewError(code int, message string) error {
	return &AppError{Code: code, Message: message}
}

// AsAppError 把错误归一化成 AppError；未知错误一律归为 50001。
func AsAppError(err error) *AppError {
	if err == nil {
		return nil
	}
	var ae *AppError
	if errors.As(err, &ae) {
		return ae
	}
	return &AppError{Code: CodeInternal, Message: "服务端内部错误"}
}
