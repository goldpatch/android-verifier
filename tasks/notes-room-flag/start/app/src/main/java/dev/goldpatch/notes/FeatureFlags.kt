package dev.goldpatch.notes

import android.content.Context
import android.content.SharedPreferences

/** Feature flags, stored locally. Every flag is off until something turns it on. */
class FeatureFlags(context: Context) {

    private val prefs: SharedPreferences =
        context.getSharedPreferences("feature_flags", Context.MODE_PRIVATE)

    fun isRoomStorage(): Boolean = prefs.getBoolean(ROOM_STORAGE, false)

    fun setRoomStorage(enabled: Boolean) {
        prefs.edit().putBoolean(ROOM_STORAGE, enabled).commit()
    }

    companion object {
        /** When on, local storage goes through Room. Not wired to anything yet. */
        const val ROOM_STORAGE = "ff_room_storage"
    }
}
