package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"

	"promptenhancer/internal/model"
	"promptenhancer/internal/provider"
)

// genFake 是可配置返回文本与错误的生成专用 Provider，并计数调用次数验证零重试。
type genFake struct {
	mu       sync.Mutex
	calls    int
	text     string
	err      error
	lastSys  string
	lastUser string
}

func (g *genFake) Protocol() string { return model.ProtocolOpenAI }

func (g *genFake) TestConnection(context.Context, model.ModelConfig) model.TestResult {
	return model.TestResult{OK: true, Message: "连接正常"}
}

func (g *genFake) Complete(_ context.Context, _ model.ModelConfig, sys, user string) (string, model.Usage, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	g.calls++
	g.lastSys, g.lastUser = sys, user
	if g.err != nil {
		return "", model.Usage{}, g.err
	}
	return g.text, model.Usage{PromptTokens: 10, CompletionTokens: 20}, nil
}

func (g *genFake) Stream(_ context.Context, _ model.ModelConfig, _, _ string) (<-chan provider.Chunk, error) {
	ch := make(chan provider.Chunk, 1)
	ch <- provider.Chunk{Done: true}
	close(ch)
	return ch, nil
}

func (g *genFake) state() (int, string, string) {
	g.mu.Lock()
	defer g.mu.Unlock()
	return g.calls, g.lastSys, g.lastUser
}

func genServer(t *testing.T, text string, err error) (*httptest.Server, *genFake) {
	t.Helper()
	fake := &genFake{text: text, err: err}
	registry := provider.NewRegistry()
	registry.Register(fake)
	srv, _ := buildTestServer(t, registry)
	return srv, fake
}

const validSceneJSON = `{
  "scene_key": "development",
  "scene_label": "开发",
  "task_type": "code_review",
  "task_label": "代码审查",
  "rules": "请审查代码的边界条件。"
}`

func postGenerate(t *testing.T, srv *httptest.Server, path string, body any) (int, envelope) {
	t.Helper()
	status, raw := request(t, srv, "POST", path, "1000", body)
	var env envelope
	if err := json.Unmarshal(raw, &env); err != nil {
		t.Fatalf("unmarshal envelope: %v raw=%s", err, raw)
	}
	return status, env
}

func TestGenerateSceneValidJSON(t *testing.T) {
	srv, fake := genServer(t, validSceneJSON, nil)
	defer srv.Close()
	mid := createModel(t, srv, "1000", "gen-scene")
	status, env := postGenerate(t, srv, "/api/v1/generate/scene", map[string]any{
		"description": "帮我审查这段代码", "model_id": mid,
	})
	if status != http.StatusOK || env.Code != 0 {
		t.Fatalf("status=%d env=%+v", status, env)
	}
	var got model.SceneGeneration
	if err := json.Unmarshal(env.Data, &got); err != nil {
		t.Fatal(err)
	}
	if got.SceneKey != "development" || got.TaskType != "code_review" ||
		got.SceneLabel != "开发" || got.TaskLabel != "代码审查" ||
		got.Rules != model.BuiltinRulesFor("code_review") {
		t.Fatalf("回填不符: %+v", got)
	}
	calls, _, _ := fake.state()
	if calls != 1 {
		t.Fatalf("期望零重试调用 1 次，实际 %d", calls)
	}
}

func TestGenerateSceneFencedJSON(t *testing.T) {
	fenced := "```json\n" + validSceneJSON + "\n```"
	srv, _ := genServer(t, fenced, nil)
	defer srv.Close()
	mid := createModel(t, srv, "1000", "gen-fence")
	status, env := postGenerate(t, srv, "/api/v1/generate/scene", map[string]any{
		"description": "审查代码", "model_id": mid,
	})
	if status != http.StatusOK || env.Code != 0 {
		t.Fatalf("围栏 JSON 未解析: status=%d env=%+v", status, env)
	}
}

func TestGenerateSceneInvalidResults(t *testing.T) {
	cases := []struct {
		name string
		text string
	}{
		{"大写 key", strings.Replace(validSceneJSON, `"scene_key": "development"`, `"scene_key": "Development"`, 1)},
		{"下划线开头", strings.Replace(validSceneJSON, `"scene_key": "development"`, `"scene_key": "_dev"`, 1)},
		{"字段缺失", `{"scene_key":"development","scene_label":"开发","task_type":"general","task_label":"通用"}`},
		{"非 JSON", "我不是 JSON"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			srv, _ := genServer(t, tc.text, nil)
			defer srv.Close()
			mid := createModel(t, srv, "1000", "gen-invalid")
			status, env := postGenerate(t, srv, "/api/v1/generate/scene", map[string]any{
				"description": "审查代码", "model_id": mid,
			})
			if status != http.StatusUnprocessableEntity || env.Code != model.CodeGenerateInvalid {
				t.Fatalf("期望 42209: status=%d env=%+v", status, env)
			}
		})
	}
}

func TestGenerateRulesRawAndNoSixElements(t *testing.T) {
	rules := "第1条：先读需求。\n第2条：列出边界 {{CASE}}。\n## ① 自定义标题"
	srv, fake := genServer(t, rules, nil)
	defer srv.Close()
	mid := createModel(t, srv, "1000", "gen-rules")
	status, env := postGenerate(t, srv, "/api/v1/generate/rules", map[string]any{
		"description": "写一段审查规则", "model_id": mid,
	})
	if status != http.StatusOK || env.Code != 0 {
		t.Fatalf("status=%d env=%+v", status, env)
	}
	var got model.RulesGeneration
	if err := json.Unmarshal(env.Data, &got); err != nil {
		t.Fatal(err)
	}
	if got.Rules != rules {
		t.Fatalf("rules 被改写: got=%q want=%q", got.Rules, rules)
	}
	_, sys, _ := fake.state()
	for _, kw := range []string{"不套六要素", "不预设格式", "内容完全由用户描述决定"} {
		if !strings.Contains(sys, kw) {
			t.Fatalf("rules system prompt 缺少 %q: %s", kw, sys)
		}
	}
	calls, _, _ := fake.state()
	if calls != 1 {
		t.Fatalf("零重试失败: calls=%d", calls)
	}
}

func TestGenerateRulesUnlockedFormatCanSave(t *testing.T) {
	srv, _ := genServer(t, "", nil)
	defer srv.Close()
	unlocked := "允许 {{ 占位与 ## ① 标题字面量"
	status, raw := request(t, srv, "POST", "/api/v1/scenes", "1000", map[string]any{
		"scene_key": "custom", "scene_label": "自定义", "task_type": "custom_task",
		"task_label": "自定义任务", "rules": unlocked,
	})
	if status != http.StatusCreated {
		t.Fatalf("解禁后应可保存 rules: status=%d body=%s", status, raw)
	}
	var env envelope
	_ = json.Unmarshal(raw, &env)
	var saved model.Scene
	_ = json.Unmarshal(env.Data, &saved)
	if saved.Rules != unlocked {
		t.Fatalf("rules 未原样保存: %+v", saved)
	}
}

func TestGenerateValidationAndOwnership(t *testing.T) {
	srv, _ := genServer(t, validSceneJSON, nil)
	defer srv.Close()
	mid := createModel(t, srv, "1000", "gen-owner")

	longDesc := strings.Repeat("字", 2001)
	status, env := postGenerate(t, srv, "/api/v1/generate/scene", map[string]any{
		"description": longDesc, "model_id": mid,
	})
	if status != http.StatusBadRequest || env.Code != model.CodeBadRequest {
		t.Fatalf("超长 description: status=%d env=%+v", status, env)
	}

	status, env = postGenerate(t, srv, "/api/v1/generate/scene", map[string]any{
		"description": "审查代码",
	})
	if status != http.StatusUnprocessableEntity || env.Code != model.CodeNoModel {
		t.Fatalf("未选模型: status=%d env=%+v", status, env)
	}

	status, raw := request(t, srv, "POST", "/api/v1/generate/scene", "2000", map[string]any{
		"description": "审查代码", "model_id": mid,
	})
	var env2 envelope
	_ = json.Unmarshal(raw, &env2)
	if status != http.StatusNotFound || env2.Code != model.CodeNotFound {
		t.Fatalf("跨 uid 模型应不可见: status=%d env=%+v", status, env2)
	}

	status, env = postGenerate(t, srv, "/app/prompt-enhancer/api/v1/generate/scene", map[string]any{
		"description": "审查代码", "model_id": mid,
	})
	if status != http.StatusOK || env.Code != 0 {
		t.Fatalf("网关前缀调不通: status=%d env=%+v", status, env)
	}
}

func TestGenerateUpstreamErrorNotSwallowed(t *testing.T) {
	srv, fake := genServer(t, "", &provider.ProviderError{Kind: "rate_limit", Message: "上游限流"})
	defer srv.Close()
	mid := createModel(t, srv, "1000", "gen-upstream")
	status, env := postGenerate(t, srv, "/api/v1/generate/rules", map[string]any{
		"description": "写规则", "model_id": mid,
	})
	if status != http.StatusUnprocessableEntity || env.Code != model.CodeRateLimit {
		t.Fatalf("上游错误不得吞成 42209: status=%d env=%+v", status, env)
	}
	calls, _, _ := fake.state()
	if calls != 1 {
		t.Fatalf("上游失败也应仅调用一次: calls=%d", calls)
	}
}
