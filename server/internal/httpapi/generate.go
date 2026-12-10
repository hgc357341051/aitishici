package httpapi

import (
	"net/http"

	"promptenhancer/internal/model"
)

func (a *api) generateScene(w http.ResponseWriter, r *http.Request, uid string) {
	var in model.GenerateSceneRequest
	if !decode(w, r, &in) {
		return
	}
	out, err := a.deps.Generator.GenerateScene(r.Context(), uid, in)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, out, "")
}

func (a *api) generateRules(w http.ResponseWriter, r *http.Request, uid string) {
	var in model.GenerateRulesRequest
	if !decode(w, r, &in) {
		return
	}
	out, err := a.deps.Generator.GenerateRules(r.Context(), uid, in)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, out, "")
}
