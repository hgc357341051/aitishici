// Package service 承载业务规则；不依赖 HTTP 对象，不返回 HTTP 响应。
package service

import (
	"errors"
	"regexp"
	"strconv"
	"strings"
	"unicode/utf8"

	"promptenhancer/internal/model"
	"promptenhancer/internal/provider"
	"promptenhancer/internal/store"
)

var (
	headerNamePattern = regexp.MustCompile(`^[A-Za-z0-9-]+$`)
	forbiddenHeaders  = map[string]bool{"authorization": true, "host": true, "content-length": true}
)

// normalizeWrite 把 PATCH 的「省略」合并到旧值，再统一校验。
// base 为 nil 表示创建；api_key 指针为 nil 表示保持，空串表示清空。
func normalizeWrite(in model.ModelWrite, base *model.ModelConfig) (model.ModelConfig, error) {
	var out model.ModelConfig
	if base != nil {
		out = *base
	}
	if in.Name != nil {
		out.Name = *in.Name
	}
	if in.Protocol != nil {
		out.Protocol = *in.Protocol
	} else if base == nil {
		out.Protocol = model.ProtocolOpenAI
	}
	if in.BaseURL != nil {
		out.BaseURL = *in.BaseURL
	}
	if in.ModelName != nil {
		out.ModelName = *in.ModelName
	}
	// GroupID 为空串表示显式移回未分组；省略表示保持原值。
	if in.GroupID != nil {
		out.GroupID = *in.GroupID
	}
	// Enabled 省略表示保持原值（含旧数据 nil=启用）；新建默认启用。
	if in.Enabled != nil {
		out.Enabled = boolPtr(*in.Enabled)
	} else if base == nil {
		out.Enabled = boolPtr(true)
	}
	if in.TimeoutMS != nil {
		out.TimeoutMS = *in.TimeoutMS
	} else if base == nil {
		out.TimeoutMS = 30000
	}
	if in.Capabilities != nil {
		out.Capabilities = *in.Capabilities
	}
	if in.CustomHeaders != nil {
		out.CustomHeaders = in.CustomHeaders
	}
	if in.MaxInputTokens != nil {
		out.MaxInputTokens = intPtr(*in.MaxInputTokens)
	}
	if in.MaxOutputTokens != nil {
		out.MaxOutputTokens = intPtr(*in.MaxOutputTokens)
	}
	if in.APIKey != nil {
		out.APIKeyPlain = *in.APIKey
	}
	if out.Name == "" || utf8.RuneCountInString(out.Name) > 50 {
		return out, model.NewError(model.CodeBadRequest, "name 长度必须在 1-50 字符之间")
	}
	if out.Protocol != model.ProtocolOpenAI && out.Protocol != model.ProtocolAnthropic {
		return out, model.NewError(model.CodeBadRequest, "protocol 仅支持 openai_compatible 或 anthropic")
	}
	if err := provider.ValidateBaseURL(out.BaseURL); err != nil {
		return out, model.NewError(model.CodeBadRequest, "base_url "+err.Error())
	}
	if out.ModelName == "" || utf8.RuneCountInString(out.ModelName) > 128 {
		return out, model.NewError(model.CodeBadRequest, "model_name 长度必须在 1-128 字符之间")
	}
	if out.TimeoutMS < 1000 || out.TimeoutMS > 120000 {
		return out, model.NewError(model.CodeBadRequest, "timeout_ms 必须在 1000-120000 之间")
	}
	if err := validateHeaders(out.CustomHeaders); err != nil {
		return out, err
	}
	if err := validateTokenLimit(out.MaxInputTokens, 262144, "max_input_tokens"); err != nil {
		return out, err
	}
	if err := validateTokenLimit(out.MaxOutputTokens, 65536, "max_output_tokens"); err != nil {
		return out, err
	}
	if base == nil && out.APIKeyPlain == "" {
		return out, model.NewError(model.CodeBadRequest, "api_key 不能为空")
	}
	return out, nil
}

// validateTokenLimit 只校验范围；0 / null 表示使用提供商默认值，不参与 Provider 请求。
func validateTokenLimit(value *int, max int, field string) error {
	if value == nil {
		return nil
	}
	if *value < 0 || *value > max {
		return model.NewError(model.CodeBadRequest, field+" 必须在 0-"+strconv.Itoa(max)+" 之间")
	}
	return nil
}

func intPtr(v int) *int { return &v }
func boolPtr(v bool) *bool { return &v }

func validateHeaders(headers map[string]string) error {
	if len(headers) > 10 {
		return model.NewError(model.CodeBadRequest, "custom_headers 最多 10 项")
	}
	for name, value := range headers {
		if !headerNamePattern.MatchString(name) || forbiddenHeaders[strings.ToLower(name)] {
			return model.NewError(model.CodeBadRequest, "custom_headers 含非法 header 名: "+name)
		}
		if strings.ContainsAny(value, "\r\n") {
			return model.NewError(model.CodeBadRequest, "custom_headers 的值不能含换行")
		}
	}
	return nil
}

// inlineTestConfig 为「测试尚未保存的配置」构造临时模型，不落盘。
func inlineTestConfig(in model.TestRequest) (model.ModelConfig, error) {
	write := model.ModelWrite{
		Protocol: in.Protocol, BaseURL: in.BaseURL, APIKey: in.APIKey,
		ModelName: in.ModelName, CustomHeaders: in.CustomHeaders, TimeoutMS: in.TimeoutMS,
	}
	name := "inline-test"
	write.Name = &name
	cfg, err := normalizeWrite(write, nil)
	if err != nil {
		return model.ModelConfig{}, err
	}
	return cfg, nil
}

// mapNotFound 把仓储哨兵错误归一化成业务错误。
func mapNotFound(err error) error {
	if errors.Is(err, errNotFound) {
		return model.NewError(model.CodeNotFound, "资源不存在或不属于当前用户")
	}
	return err
}

var errNotFound = store.ErrNotFound
