package dev.goldpatch.notes.data.sqlite

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import dev.goldpatch.notes.NotesApp

/**
 * The app's database. Three schema versions have shipped:
 *
 * - v1: `notes(id, title, body, created_at)`
 * - v2: `notes.pinned` (0/1, default 0)
 * - v3: `folders(id, name)` and `notes.folder_id` (nullable)
 *
 * Every user upgrades through [onUpgrade], one step at a time.
 */
class NotesDbHelper(context: Context) : SQLiteOpenHelper(context, NotesApp.DATABASE_NAME, null, VERSION) {

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            "CREATE TABLE notes (" +
                "id INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, " +
                "title TEXT NOT NULL, " +
                "body TEXT NOT NULL, " +
                "created_at INTEGER NOT NULL, " +
                "pinned INTEGER NOT NULL DEFAULT 0, " +
                "folder_id INTEGER)"
        )
        db.execSQL("CREATE TABLE folders (id INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, name TEXT NOT NULL)")
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        var version = oldVersion
        while (version < newVersion) {
            when (version) {
                1 -> upgradeToV2(db)
                2 -> upgradeToV3(db)
                else -> throw IllegalStateException("No upgrade from database version $version")
            }
            version++
        }
    }

    private fun upgradeToV2(db: SQLiteDatabase) {
        db.execSQL("ALTER TABLE notes ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
    }

    private fun upgradeToV3(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE folders (id INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, name TEXT NOT NULL)")
        db.execSQL("ALTER TABLE notes ADD COLUMN folder_id INTEGER")
    }

    companion object {
        const val VERSION = 3
    }
}
