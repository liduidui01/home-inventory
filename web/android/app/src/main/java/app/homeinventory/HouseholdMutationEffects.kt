package app.homeinventory

import org.json.JSONObject

/** Native-only scheduling decisions; an HTTP success or an old receipt is not a new write. */
internal object HouseholdMutationEffects {
    private val aiUndo = Regex("^/ai/actions/[a-zA-Z0-9_-]{1,80}/undo$")

    fun shouldRebuild(path:String,method:String,response:JSONObject):Boolean {
        val status=response.value("status")
        if(status !is Int || status !in 200..299 || method=="GET" || method=="HEAD")return false
        val route=path.substringBefore('?')
        if(route.startsWith("/ui/")){
            if(method!="POST"||(route!="/ui/actions"&&!Regex("^/ui/actions/[a-zA-Z0-9_-]{1,80}/undo$").matches(route))||response.value("business_changed")!=true)return false
            val operations=runCatching{JSONObject(response.getString("content")).optJSONArray("operations")?.objects()}.getOrNull()
            return operations.isNullOrEmpty()||operations.any{it.optString("action")!="reorder"}
        }
        if(route.startsWith("/ai/")) {
            if(method!="POST" || route!="/ai/actions/commit" && !aiUndo.matches(route) && route!="/ai/household/commit" && !Regex("^/ai/household/[a-zA-Z0-9_-]{1,80}/undo$").matches(route))return false
            return response.value("business_changed")==true
        }
        return !HouseholdStore.isReadOnlyRequest(path,method)
    }
}
