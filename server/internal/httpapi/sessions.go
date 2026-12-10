package httpapi

import "net/http"

// E01 说明：page/limit 是字符串边界值；service.SessionService.List 内统一用
// strconv.Atoi + 40001 早返回，Go 边界校验不依赖 JS 校验库。
func (a *api) listSessions(w http.ResponseWriter, r *http.Request, uid string) {
	page := r.URL.Query().Get("page")
	limit := r.URL.Query().Get("limit")
	result, note, err := a.deps.Sessions.List(uid, page, limit)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, result, note)
}

func (a *api) getSession(w http.ResponseWriter, r *http.Request, uid string) {
	session, err := a.deps.Sessions.Get(uid, r.PathValue("id"))
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, session, "")
}

func (a *api) deleteSession(w http.ResponseWriter, r *http.Request, uid string) {
	if err := a.deps.Sessions.Delete(uid, r.PathValue("id")); err != nil {
		failure(w, err)
		return
	}
	noContent(w)
}
