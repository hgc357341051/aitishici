package httpapi

import (
	"encoding/json"
	"fmt"
	"net/http"

	"promptenhancer/internal/enhancer"
	"promptenhancer/internal/model"
)

func (a *api) enhance(w http.ResponseWriter, r *http.Request, uid string) {
	var in model.EnhanceRequest
	if !decode(w, r, &in) {
		return
	}
	in.Stream = false
	result, note, err := a.deps.Enhancer.Enhance(r.Context(), uid, in)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, result, note)
}

type deltaEvent struct {
	Type string `json:"type"`
	Text string `json:"text"`
}

type doneEvent struct {
	Type      string         `json:"type"`
	ID        string         `json:"id"`
	Elements  model.Elements `json:"elements"`
	Usage     model.Usage    `json:"usage"`
	CreatedAt string         `json:"created_at"`
	Message   string         `json:"message,omitempty"`
}

type errorEvent struct {
	Type    string `json:"type"`
	Code    int    `json:"code"`
	Message string `json:"message"`
}

func (a *api) enhanceStream(w http.ResponseWriter, r *http.Request, uid string) {
	var in model.EnhanceRequest
	if !decode(w, r, &in) {
		return
	}
	in.Stream = true
	events, err := a.deps.Enhancer.Stream(r.Context(), uid, in)
	if err != nil {
		failure(w, err)
		return
	}
	flusher, ok := w.(http.Flusher)
	if !ok {
		failure(w, model.NewError(model.CodeInternal, "服务端内部错误"))
		return
	}
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")
	w.Header().Set("X-Accel-Buffering", "no")
	w.WriteHeader(http.StatusOK)
	flusher.Flush()
	for ev := range events {
		if r.Context().Err() != nil {
			return
		}
		writeSSE(w, flusher, ev)
	}
	_, _ = fmt.Fprint(w, "data: [DONE]\n\n")
	flusher.Flush()
}

func writeSSE(w http.ResponseWriter, flusher http.Flusher, ev enhancer.Event) {
	var payload any
	switch ev.Type {
	case "delta":
		payload = deltaEvent{Type: "delta", Text: ev.Text}
	case "done":
		if ev.Result == nil {
			return
		}
		payload = doneEvent{
			Type: "done", ID: ev.Result.ID, Elements: ev.Result.Elements,
			Usage: ev.Result.Usage, CreatedAt: ev.Result.CreatedAt, Message: ev.Message,
		}
	case "error":
		payload = errorEvent{Type: "error", Code: ev.Code, Message: ev.Message}
	default:
		return
	}
	raw, err := json.Marshal(payload)
	if err != nil {
		return
	}
	_, _ = fmt.Fprintf(w, "data: %s\n\n", raw)
	flusher.Flush()
}
