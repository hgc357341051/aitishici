package provider

import (
	"context"
	"sort"
	"strings"

	"promptenhancer/internal/model"
)

// DedupeModels 按 ID 去重并稳定排序：上游顺序不稳定，展示层保持确定序。
// 服务层在拿到任何 Provider 的列表后统一调用，不依赖各实现自觉。
func DedupeModels(items []model.UpstreamModel) []model.UpstreamModel {
	seen := make(map[string]bool, len(items))
	out := items[:0]
	for _, item := range items {
		id := strings.TrimSpace(item.ID)
		if id == "" || seen[id] {
			continue
		}
		seen[id] = true
		item.ID = id
		if item.DisplayName == id {
			item.DisplayName = ""
		}
		out = append(out, item)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ID < out[j].ID })
	return out
}

// ListModels 挂在 OpenAI Provider 上，使其满足 ModelLister：
// 请求 GET {base_url}/models；失败语义与 TestConnection 一致。
func (p *OpenAI) ListModels(ctx context.Context, m model.ModelConfig) (model.UpstreamModelList, error) {
	if err := ValidateBaseURL(m.BaseURL); err != nil {
		return model.UpstreamModelList{}, errInvalidResponse
	}
	req, err := newRequest(ctx, httpMethodGet, endpoint(m.BaseURL, "/models"), nil, p.headers(m))
	if err != nil {
		return model.UpstreamModelList{}, errInvalidResponse
	}
	resp, err := newClient().Do(req)
	if err != nil {
		return model.UpstreamModelList{}, doError(ctx, err)
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return model.UpstreamModelList{}, statusError(resp.StatusCode)
	}
	data, err := readLimited(resp.Body)
	if err != nil {
		return model.UpstreamModelList{}, err
	}
	var out struct {
		Data []struct {
			ID      string `json:"id"`
			OwnedBy string `json:"owned_by"`
		} `json:"data"`
	}
	if err = decodeJSON(data, &out); err != nil {
		return model.UpstreamModelList{}, err
	}
	items := make([]model.UpstreamModel, 0, len(out.Data))
	for _, item := range out.Data {
		items = append(items, model.UpstreamModel{ID: item.ID, OwnedBy: item.OwnedBy})
	}
	return model.UpstreamModelList{OK: true, Models: DedupeModels(items)}, nil
}

// ListModels 挂在 Anthropic Provider 上，使其满足 ModelLister：
// 请求 GET {base_url}/v1/models?limit=100（base_url 通常填 https://api.anthropic.com）。
func (p *Anthropic) ListModels(ctx context.Context, m model.ModelConfig) (model.UpstreamModelList, error) {
	if err := ValidateBaseURL(m.BaseURL); err != nil {
		return model.UpstreamModelList{}, errInvalidResponse
	}
	req, err := newRequest(ctx, httpMethodGet, endpoint(m.BaseURL, "/v1/models?limit=100"), nil, p.headers(m))
	if err != nil {
		return model.UpstreamModelList{}, errInvalidResponse
	}
	resp, err := newClient().Do(req)
	if err != nil {
		return model.UpstreamModelList{}, doError(ctx, err)
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return model.UpstreamModelList{}, statusError(resp.StatusCode)
	}
	data, err := readLimited(resp.Body)
	if err != nil {
		return model.UpstreamModelList{}, err
	}
	var out struct {
		Data []struct {
			ID          string `json:"id"`
			DisplayName string `json:"display_name"`
		} `json:"data"`
	}
	if err = decodeJSON(data, &out); err != nil {
		return model.UpstreamModelList{}, err
	}
	items := make([]model.UpstreamModel, 0, len(out.Data))
	for _, item := range out.Data {
		items = append(items, model.UpstreamModel{ID: item.ID, DisplayName: item.DisplayName})
	}
	return model.UpstreamModelList{OK: true, Models: DedupeModels(items)}, nil
}
