package provider

import (
	"context"
	"encoding/json"

	"promptenhancer/internal/model"
)

// Anthropic 实现 Anthropic 原生 Messages API。
type Anthropic struct{}

func (p *Anthropic) Protocol() string { return model.ProtocolAnthropic }

type anthropicMessage struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}

type anthropicRequest struct {
	Model     string             `json:"model"`
	System    string             `json:"system"`
	Messages  []anthropicMessage `json:"messages"`
	MaxTokens int                `json:"max_tokens"`
	Stream    bool               `json:"stream"`
}

type anthropicUsage struct {
	InputTokens  int `json:"input_tokens"`
	OutputTokens int `json:"output_tokens"`
}

type anthropicResponse struct {
	Content []struct {
		Text string `json:"text"`
	} `json:"content"`
	Usage anthropicUsage `json:"usage"`
}

type anthropicStreamEvent struct {
	Type  string `json:"type"`
	Delta struct {
		Text string `json:"text"`
	} `json:"delta"`
	Usage anthropicUsage `json:"usage"`
	Error *struct {
		Message string `json:"message"`
	} `json:"error"`
}

func (p *Anthropic) headers(m model.ModelConfig) map[string]string {
	h := map[string]string{
		"x-api-key":         m.APIKeyPlain,
		"anthropic-version": "2023-06-01",
	}
	for k, v := range m.CustomHeaders {
		h[k] = v
	}
	return h
}

func (p *Anthropic) payload(m model.ModelConfig, sys, user string, stream bool) anthropicRequest {
	return anthropicRequest{
		Model: m.ModelName, System: sys,
		Messages:  []anthropicMessage{{Role: "user", Content: user}},
		MaxTokens: 4096, Stream: stream,
	}
}

func (p *Anthropic) TestConnection(ctx context.Context, m model.ModelConfig) (result model.TestResult) {
	defer func() {
		if recover() != nil {
			result = model.TestResult{OK: false, Reason: "invalid_response", Message: "上游响应格式非法"}
		}
	}()
	_, _, err := p.Complete(ctx, m, "连接测试", "请回复 OK")
	if err != nil {
		pe := AsProviderError(err)
		return model.TestResult{OK: false, Reason: pe.Kind, Message: pe.Message}
	}
	return model.TestResult{OK: true, Message: "连接正常"}
}

func (p *Anthropic) Complete(ctx context.Context, m model.ModelConfig, sys, user string) (text string, usage model.Usage, err error) {
	defer func() {
		if recover() != nil {
			err = errInvalidResponse
		}
	}()
	if err = ValidateBaseURL(m.BaseURL); err != nil {
		return "", model.Usage{}, errInvalidResponse
	}
	target := endpoint(m.BaseURL, "/v1/messages")
	req, reqErr := newRequest(ctx, httpMethodPost, target, p.payload(m, sys, user, false), p.headers(m))
	if reqErr != nil {
		return "", model.Usage{}, errInvalidResponse
	}
	resp, doErr := newClient().Do(req)
	if doErr != nil {
		return "", model.Usage{}, doError(ctx, doErr)
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return "", model.Usage{}, statusError(resp.StatusCode)
	}
	data, readErr := readLimited(resp.Body)
	if readErr != nil {
		return "", model.Usage{}, readErr
	}
	var out anthropicResponse
	if err = decodeJSON(data, &out); err != nil {
		return "", model.Usage{}, err
	}
	for _, block := range out.Content {
		text += block.Text
	}
	if text == "" {
		return "", model.Usage{}, errInvalidResponse
	}
	usage = model.Usage{PromptTokens: out.Usage.InputTokens, CompletionTokens: out.Usage.OutputTokens}
	return text, usage, nil
}

func (p *Anthropic) Stream(ctx context.Context, m model.ModelConfig, sys, user string) (<-chan Chunk, error) {
	if err := ValidateBaseURL(m.BaseURL); err != nil {
		return nil, errInvalidResponse
	}
	target := endpoint(m.BaseURL, "/v1/messages")
	parse := func(eventName, data string) (string, bool, *ProviderError) {
		var event anthropicStreamEvent
		if json.Unmarshal([]byte(data), &event) != nil {
			return "", false, nil
		}
		if event.Error != nil {
			return "", false, errInvalidResponse
		}
		switch event.Type {
		case "message_start":
			var start struct {
				Message struct {
					Usage anthropicUsage `json:"usage"`
				} `json:"message"`
			}
			if json.Unmarshal([]byte(data), &start) == nil {
				sink := currentUsage(ctx)
				sink.PromptTokens = start.Message.Usage.InputTokens
			}
			return "", false, nil
		case "content_block_delta":
			return event.Delta.Text, false, nil
		case "message_delta":
			if event.Usage.OutputTokens > 0 {
				sink := currentUsage(ctx)
				sink.CompletionTokens = event.Usage.OutputTokens
			}
			return "", false, nil
		case "message_stop":
			return "", true, nil
		default:
			return "", false, nil
		}
	}
	return runSSE(ctx, target, p.payload(m, sys, user, true), p.headers(m), parse), nil
}

// currentUsage 读取增强服务放入 context 的用量槽；不存在时返回零值副本。
func currentUsage(ctx context.Context) *model.Usage {
	if sink, ok := ctx.Value(usageSinkKey{}).(*model.Usage); ok && sink != nil {
		return sink
	}
	return &model.Usage{}
}
