package httpapi

import (
	"net/http"

	"promptenhancer/internal/enhancer"
	"promptenhancer/internal/generator"
	"promptenhancer/internal/service"
)

var prefixes = []string{"/api/v1", gatewayBase + "/api/v1"}

// Deps 由 cmd/prompt-enhancer 装配；httpapi 不自行构造任何依赖。
type Deps struct {
	Models    *service.ModelService
	Groups    *service.GroupService
	Scenes    *service.SceneService
	Sessions  *service.SessionService
	Enhancer  *enhancer.Service
	Generator *generator.Service
	DevUID    string
	WebDir    string
}

type api struct{ deps Deps }

// NewRouter 同时注册网关前缀与本地开发前缀，最后挂静态兜底，并包一层访问日志。
// Go 1.22 的 method pattern 精确路由优先于 "/"，API 端点不会被兜底吃掉。
func NewRouter(d Deps) http.Handler {
	a := &api{deps: d}
	mux := http.NewServeMux()
	for _, prefix := range prefixes {
		a.routes(mux, prefix)
	}
	mux.HandleFunc("/", staticFallback(d.WebDir, gatewayBase))
	return logging(rejectDotDot(mux))
}

func (a *api) routes(mux *http.ServeMux, p string) {
	mux.HandleFunc("GET "+p+"/health", a.health)
	mux.HandleFunc("GET "+p+"/models", withUID(a.deps.DevUID, a.listModels))
	mux.HandleFunc("POST "+p+"/models", withUID(a.deps.DevUID, a.createModel))
	mux.HandleFunc("POST "+p+"/models/test", withUID(a.deps.DevUID, a.testModel))
	mux.HandleFunc("POST "+p+"/models/available", withUID(a.deps.DevUID, a.inlineAvailableModels))
	mux.HandleFunc("GET "+p+"/models/available/{id}", withUID(a.deps.DevUID, a.availableModels))
	mux.HandleFunc("POST "+p+"/models/import", withUID(a.deps.DevUID, a.importModels))
	mux.HandleFunc("POST "+p+"/models/batch-delete", withUID(a.deps.DevUID, a.batchDeleteModels))
	mux.HandleFunc("POST "+p+"/models/batch-status", withUID(a.deps.DevUID, a.batchSetModelStatus))
	mux.HandleFunc("POST "+p+"/models/batch-group", withUID(a.deps.DevUID, a.batchSetModelGroup))
	mux.HandleFunc("PATCH "+p+"/models/{id}", withUID(a.deps.DevUID, a.updateModel))
	mux.HandleFunc("DELETE "+p+"/models/{id}", withUID(a.deps.DevUID, a.deleteModel))
	mux.HandleFunc("GET "+p+"/model-groups", withUID(a.deps.DevUID, a.listGroups))
	mux.HandleFunc("POST "+p+"/model-groups", withUID(a.deps.DevUID, a.createGroup))
	mux.HandleFunc("PATCH "+p+"/model-groups/{id}", withUID(a.deps.DevUID, a.updateGroup))
	mux.HandleFunc("DELETE "+p+"/model-groups/{id}", withUID(a.deps.DevUID, a.deleteGroup))
	mux.HandleFunc("POST "+p+"/enhance", withUID(a.deps.DevUID, a.enhance))
	mux.HandleFunc("POST "+p+"/enhance/stream", withUID(a.deps.DevUID, a.enhanceStream))
	mux.HandleFunc("POST "+p+"/generate/scene", withUID(a.deps.DevUID, a.generateScene))
	mux.HandleFunc("POST "+p+"/generate/rules", withUID(a.deps.DevUID, a.generateRules))
	mux.HandleFunc("GET "+p+"/sessions", withUID(a.deps.DevUID, a.listSessions))
	mux.HandleFunc("GET "+p+"/sessions/{id}", withUID(a.deps.DevUID, a.getSession))
	mux.HandleFunc("DELETE "+p+"/sessions/{id}", withUID(a.deps.DevUID, a.deleteSession))
	mux.HandleFunc("GET "+p+"/scenes", withUID(a.deps.DevUID, a.listScenes))
	mux.HandleFunc("POST "+p+"/scenes", withUID(a.deps.DevUID, a.createScene))
	mux.HandleFunc("GET "+p+"/scenes/{id}", withUID(a.deps.DevUID, a.getScene))
	mux.HandleFunc("PATCH "+p+"/scenes/{id}", withUID(a.deps.DevUID, a.updateScene))
	mux.HandleFunc("DELETE "+p+"/scenes/{id}", withUID(a.deps.DevUID, a.deleteScene))
}

func (a *api) health(w http.ResponseWriter, _ *http.Request) {
	success(w, http.StatusOK, map[string]string{"status": "ok"}, "")
}
