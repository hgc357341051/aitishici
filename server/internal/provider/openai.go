package provider

import (
	"context"
	"encoding/json"
	"strings"

	"promptenhancer/internal/model"
)

// OpenAI 实现 OpenAI 兼容协议，含默认关闭的 responses_api 高级分支。
type OpenAI struct{}

func (p *OpenAI) Protocol() string { return model.ProtocolOpenAI }

type oaMessage struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}

type oaRequest struct {
	Model     string      `json:"model"`
	Messages  []oaMessage `json:"messages"`
	Stream    bool        `json:"stream"`
	MaxTokens int         `json:"max_tokens"`
}

type oaUsage struct {
	PromptTokens     int `json:"prompt_tokens"`
	CompletionTokens int `json:"completion_tokens"`
}

type oaChoice struct {
	Message struct {
		Content string `json:"content"`
	} `json:"message"`
	Delta struct {
		Content string `json:"content"`
	} `json:"delta"`
}

type oaResponse struct {
	Choices []oaChoice `json:"choices"`
	Usage   *oaUsage   `json:"usage"`
}

type oaStreamEvent struct {
	Choices []oaChoice `json:"choices"`
	Usage   *oaUsage   `json:"usage"`
	Error   *struct {
		Message string `json:"message"`
	} `json:"error"`
}

func (p *OpenAI) headers(m model.ModelConfig) map[string]string {
	h := map[string]string{"Authorization": "Bearer " + m.APIKeyPlain}
	for k, v := range m.CustomHeaders {
		h[k] = v
	}
	return h
}

// TestConnection 的失败是业务结果，不抛异常、不回显上游正文。
func (p *OpenAI) TestConnection(ctx context.Context, m model.ModelConfig) (result model.TestResult) {
	defer func() {
		if recover() != nil {
			result = model.TestResult{OK: false, Reason: "invalid_response", Message: "上游响应格式非法"}
		}
	}()
	_, usage, err := p.Complete(ctx, m, "连接测试", "请回复 OK")
	if err != nil {
		pe := AsProviderError(err)
		return model.TestResult{OK: false, Reason: pe.Kind, Message: pe.Message}
	}
	_ = usage
	return model.TestResult{OK: true, Message: "连接正常"}
}

// Complete 非流式；调用方已设置 60s 总预算。
func (p *OpenAI) Complete(ctx context.Context, m model.ModelConfig, sys, user string) (text string, usage model.Usage, err error) {
	defer func() {
		if recover() != nil {
			err = errInvalidResponse
		}
	}()
	if err = ValidateBaseURL(m.BaseURL); err != nil {
		return "", model.Usage{}, errInvalidResponse
	}
	if m.Capabilities.ResponsesAPI {
		return p.completeResponses(ctx, m, sys, user)
	}
	target := endpoint(m.BaseURL, "/chat/completions")
	payload := oaRequest{
		Model:    m.ModelName,
		Messages: []oaMessage{{Role: "system", Content: sys}, {Role: "user", Content: user}},
		Stream:   false, MaxTokens: 4096,
	}
	req, reqErr := newRequest(ctx, httpMethodPost, target, payload, p.headers(m))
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
	var out oaResponse
	if err = decodeJSON(data, &out); err != nil {
		return "", model.Usage{}, err
	}
	if len(out.Choices) == 0 {
		return "", model.Usage{}, errInvalidResponse
	}
	text = out.Choices[0].Message.Content
	if text == "" {
		text = out.Choices[0].Delta.Content
	}
	if text == "" {
		return "", model.Usage{}, errInvalidResponse
	}
	if out.Usage != nil {
		usage = model.Usage{PromptTokens: out.Usage.PromptTokens, CompletionTokens: out.Usage.CompletionTokens}
	}
	return text, usage, nil
}

// Stream 先同步校验配置，再在 goroutine 内完成 HTTP 与 SSE 解析。
func (p *OpenAI) Stream(ctx context.Context, m model.ModelConfig, sys, user string) (<-chan Chunk, error) {
	if err := ValidateBaseURL(m.BaseURL); err != nil {
		return nil, errInvalidResponse
	}
	if m.Capabilities.ResponsesAPI {
		return p.streamResponses(ctx, m, sys, user), nil
	}
	target := endpoint(m.BaseURL, "/chat/completions")
	payload := oaRequest{
		Model:    m.ModelName,
		Messages: []oaMessage{{Role: "system", Content: sys}, {Role: "user", Content: user}},
		Stream:   true, MaxTokens: 4096,
	}
	parse := func(_, data string) (string, bool, *ProviderError) {
		var event oaStreamEvent
		if json.Unmarshal([]byte(data), &event) != nil {
			return "", false, nil
		}
		if event.Error != nil {
			return "", false, errInvalidResponse
		}
		var delta string
		for _, choice := range event.Choices {
			delta += choice.Delta.Content
		}
		if event.Usage != nil {
			setUsage(ctx, model.Usage{PromptTokens: event.Usage.PromptTokens, CompletionTokens: event.Usage.CompletionTokens})
		}
		return delta, false, nil
	}
	return runSSE(ctx, target, payload, p.headers(m), parse), nil
}

// responses_api 分支：供应商差异文档未公开，标注「需实测」，MVP 默认关闭。
func (p *OpenAI) completeResponses(ctx context.Context, m model.ModelConfig, sys, user string) (string, model.Usage, error) {
	payload := map[string]any{
		"model": m.ModelName, "instructions": sys, "input": user,
		"stream": false, "max_output_tokens": 4096,
	}
	req, err := newRequest(ctx, httpMethodPost, endpoint(m.BaseURL, "/responses"), payload, p.headers(m))
	if err != nil {
		return "", model.Usage{}, errInvalidResponse
	}
	resp, err := newClient().Do(req)
	if err != nil {
		return "", model.Usage{}, doError(ctx, err)
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return "", model.Usage{}, statusError(resp.StatusCode)
	}
	data, err := readLimited(resp.Body)
	if err != nil {
		return "", model.Usage{}, err
	}
	var out struct {
		OutputText string `json:"output_text"`
		Output     []struct {
			Content []struct {
				Text string `json:"text"`
			} `json:"content"`
		} `json:"output"`
	}
	if err = decodeJSON(data, &out); err != nil {
		return "", model.Usage{}, err
	}
	text := out.OutputText
	if text == "" {
		var parts []string
		for _, item := range out.Output {
			for _, c := range item.Content {
				parts = append(parts, c.Text)
			}
		}
		text = strings.Join(parts, "")
	}
	if text == "" {
		return "", model.Usage{}, errInvalidResponse
	}
	return text, model.Usage{}, nil
}

func (p *OpenAI) streamResponses(ctx context.Context, m model.ModelConfig, sys, user string) <-chan Chunk {
	payload := map[string]any{
		"model": m.ModelName, "instructions": sys, "input": user,
		"stream": true, "max_output_tokens": 4096,
	}
	parse := func(_, data string) (string, bool, *ProviderError) {
		var event struct {
			Type     string `json:"type"`
			Delta    string `json:"delta"`
			Response struct {
				Usage struct {
					InputTokens  int `json:"input_tokens"`
					OutputTokens int `json:"output_tokens"`
				} `json:"usage"`
			} `json:"response"`
		}
		if json.Unmarshal([]byte(data), &event) != nil {
			return "", false, nil
		}
		if event.Type == "response.completed" {
			setUsage(ctx, model.Usage{PromptTokens: event.Response.Usage.InputTokens, CompletionTokens: event.Response.Usage.OutputTokens})
			return "", true, nil
		}
		if event.Type != "response.output_text.delta" {
			return "", false, nil
		}
		return event.Delta, false, nil
	}
	return runSSE(ctx, endpoint(m.BaseURL, "/responses"), payload, p.headers(m), parse)
}
