// Package httpapi 只做请求解析、服务调用与响应组装，不写业务逻辑。
package httpapi

import (
	"encoding/json"
	"errors"
	"io"
	"log"
	"net/http"

	"promptenhancer/internal/model"
)

const maxRequestBody = 1 << 20

// Envelope 是统一响应信封；message 始终存在，成功时为空串。
type Envelope struct {
	Code    int    `json:"code"`
	Data    any    `json:"data,omitempty"`
	Message string `json:"message"`
}

func success(w http.ResponseWriter, status int, data any, message string) {
	writeEnvelope(w, status, Envelope{Code: 0, Data: data, Message: message})
}

func noContent(w http.ResponseWriter) { w.WriteHeader(http.StatusNoContent) }

func failure(w http.ResponseWriter, err error) {
	ae := model.AsAppError(err)
	if ae.Code == model.CodeInternal {
		log.Printf("internal_error: %T %v", err, err)
	}
	writeEnvelope(w, statusFor(ae.Code), Envelope{Code: ae.Code, Message: ae.Message})
}

func writeEnvelope(w http.ResponseWriter, status int, body Envelope) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body)
}

func statusFor(code int) int {
	switch code {
	case model.CodeBadRequest, model.CodeUnsupported:
		return http.StatusBadRequest
	case model.CodeUnauthorized:
		return http.StatusUnauthorized
	case model.CodeNotFound:
		return http.StatusNotFound
	case model.CodeConflict, model.CodeSceneConflict:
		return http.StatusConflict
	case model.CodeTooLarge:
		return http.StatusRequestEntityTooLarge
	case model.CodeTimeout:
		return http.StatusGatewayTimeout
	case model.CodeUpstream, model.CodeAuth, model.CodeRateLimit,
		model.CodeInvalidResp, model.CodeNoModel, model.CodeDecrypt, model.CodeInvalidRules,
		model.CodeGenerateInvalid:
		return http.StatusUnprocessableEntity
	default:
		return http.StatusInternalServerError
	}
}

// decode 解析 JSON 请求体；过大返回 41301，格式错误返回 40001。
func decode(w http.ResponseWriter, r *http.Request, dst any) bool {
	r.Body = http.MaxBytesReader(w, r.Body, maxRequestBody)
	dec := json.NewDecoder(r.Body)
	if err := dec.Decode(dst); err != nil {
		var tooLarge *http.MaxBytesError
		if errors.As(err, &tooLarge) {
			failure(w, model.NewError(model.CodeTooLarge, "请求体过大"))
		} else {
			failure(w, model.NewError(model.CodeBadRequest, "请求体不是合法 JSON"))
		}
		return false
	}
	var extra any
	if err := dec.Decode(&extra); err != io.EOF {
		failure(w, model.NewError(model.CodeBadRequest, "请求体只能包含一个 JSON 对象"))
		return false
	}
	return true
}
