package httpapi_test

import (
	"bufio"
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"promptenhancer/internal/model"
)

func TestModelCRUDIdempotencyAndMasking(t *testing.T) {
	srv, dir := newTestServer(t)
	defer srv.Close()
	id := createModel(t, srv, "1000", "我的模型")
	status, data := request(t, srv, "POST", "/api/v1/models", "1000", map[string]any{
		"name": "我的模型", "protocol": "openai_compatible",
		"base_url": "http://127.0.0.1:11434/v1", "api_key": testAPIKey, "model_name": "fake-model",
	})
	if status != http.StatusConflict || !bytes.Contains(data, []byte(`"code":40901`)) {
		t.Fatalf("duplicate status=%d body=%s", status, data)
	}
	status, data = request(t, srv, "GET", "/api/v1/models", "1000", nil)
	if status != http.StatusOK {
		t.Fatalf("list status=%d body=%s", status, data)
	}
	if bytes.Contains(data, []byte(testAPIKey)) || bytes.Contains(data, []byte(`"api_key"`)) {
		t.Fatalf("plaintext key leaked: %s", data)
	}
	if !bytes.Contains(data, []byte(`api_key_masked`)) {
		t.Fatalf("missing mask: %s", data)
	}
	stored, err := os.ReadFile(filepath.Join(dir, "users", "u_1000", "models.json"))
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Contains(stored, []byte(testAPIKey)) || !bytes.Contains(stored, []byte(`"alg": "aes-256-gcm"`)) {
		t.Fatalf("models.json is not encrypted: %s", stored)
	}
	status, _ = request(t, srv, "DELETE", "/api/v1/models/"+id, "1000", nil)
	if status != http.StatusNoContent {
		t.Fatalf("delete status=%d", status)
	}
	status, _ = request(t, srv, "DELETE", "/api/v1/models/"+id, "1000", nil)
	if status != http.StatusNotFound {
		t.Fatalf("second delete status=%d", status)
	}
}

func TestSSEEventSequence(t *testing.T) {
	srv, _ := newTestServer(t)
	defer srv.Close()
	modelID := createModel(t, srv, "1000", "流式模型")
	req, err := http.NewRequest("POST", srv.URL+"/api/v1/enhance/stream", strings.NewReader(`{
		"input":"帮我审查这段代码","scene":"development","task_type":"code_review","model_id":"`+modelID+`"
	}`))
	if err != nil {
		t.Fatal(err)
	}
	req.Header.Set("X-Trim-Userid", "1000")
	resp, err := srv.Client().Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.Header.Get("Content-Type") != "text/event-stream" {
		dump, _ := io.ReadAll(resp.Body)
		t.Fatalf("content-type=%s body=%s", resp.Header.Get("Content-Type"), dump)
	}
	scanner := bufio.NewScanner(resp.Body)
	events := []string{}
	doneSeen := false
	var doneEnv doneEvent
	for scanner.Scan() {
		line := scanner.Text()
		if line == "data: [DONE]" {
			doneSeen = true
			break
		}
		if !strings.HasPrefix(line, "data: ") {
			continue
		}
		var raw struct {
			Type string `json:"type"`
			doneEvent
		}
		if err = json.Unmarshal([]byte(strings.TrimPrefix(line, "data: ")), &raw); err != nil {
			t.Fatal(err)
		}
		events = append(events, raw.Type)
		if raw.Type == "done" {
			doneEnv = raw.doneEvent
		}
	}
	if err = scanner.Err(); err != nil {
		t.Fatal(err)
	}
	if strings.Join(events, ",") != "delta,delta,done" || !doneSeen {
		t.Fatalf("events=%v doneSeen=%v", events, doneSeen)
	}
	if doneEnv.ID == "" || doneEnv.Elements.Goal != "完成代码审查" || doneEnv.Usage.CompletionTokens != 380 {
		t.Fatalf("done payload=%+v", doneEnv)
	}
	status, data := request(t, srv, "GET", "/api/v1/sessions/"+doneEnv.ID, "1000", nil)
	if status != http.StatusOK {
		t.Fatalf("session status=%d body=%s", status, data)
	}
	var sessionEnv envelope
	if err = json.Unmarshal(data, &sessionEnv); err != nil {
		t.Fatal(err)
	}
	var session model.Session
	if err = json.Unmarshal(sessionEnv.Data, &session); err != nil {
		t.Fatal(err)
	}
	if session.Enhanced != sixSectionText {
		t.Fatal("saved session does not match streamed text")
	}
}

type doneEvent struct {
	ID        string         `json:"id"`
	Elements  model.Elements `json:"elements"`
	Usage     model.Usage    `json:"usage"`
	CreatedAt string         `json:"created_at"`
}

func TestUIDIsolation(t *testing.T) {
	srv, _ := newTestServer(t)
	defer srv.Close()
	id := createModel(t, srv, "1000", "隔离模型")
	status, data := request(t, srv, "POST", "/api/v1/enhance", "1000", map[string]any{
		"input": "帮我解释这段代码", "scene": "development", "task_type": "code_explain", "model_id": id,
	})
	if status != http.StatusOK {
		t.Fatalf("enhance status=%d body=%s", status, data)
	}
	var enhanced envelope
	if err := json.Unmarshal(data, &enhanced); err != nil {
		t.Fatal(err)
	}
	var result model.EnhanceResult
	if err := json.Unmarshal(enhanced.Data, &result); err != nil {
		t.Fatal(err)
	}
	status, data = request(t, srv, "GET", "/api/v1/sessions", "2000", nil)
	if status != http.StatusOK || !bytes.Contains(data, []byte(`"total":0`)) {
		t.Fatalf("other uid list status=%d body=%s", status, data)
	}
	status, _ = request(t, srv, "GET", "/api/v1/sessions/"+result.ID, "1000", nil)
	if status != http.StatusOK {
		t.Fatalf("owner read failed status=%d", status)
	}
	status, _ = request(t, srv, "GET", "/api/v1/sessions/"+result.ID, "2000", nil)
	if status != http.StatusNotFound {
		t.Fatalf("cross uid status=%d", status)
	}
}
