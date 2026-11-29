package dev.goldpatch.notes.data.sqlite

import android.content.ContentValues
import android.database.Cursor
import dev.goldpatch.notes.data.Folder
import dev.goldpatch.notes.data.Note
import dev.goldpatch.notes.data.NotesRepository

/** [NotesRepository] on top of [NotesDbHelper]. */
class SqliteNotesRepository(private val helper: NotesDbHelper) : NotesRepository {

    override fun notes(): List<Note> =
        helper.readableDatabase.query(
            "notes", null, null, null, null, null, "pinned DESC, created_at DESC, id DESC"
        ).use { cursor -> generateSequence { if (cursor.moveToNext()) cursor.toNote() else null }.toList() }

    override fun addNote(title: String, body: String, createdAt: Long): Long {
        val values = ContentValues().apply {
            put("title", title)
            put("body", body)
            put("created_at", createdAt)
            put("pinned", 0)
        }
        return helper.writableDatabase.insertOrThrow("notes", null, values)
    }

    override fun setPinned(noteId: Long, pinned: Boolean) {
        val values = ContentValues().apply { put("pinned", if (pinned) 1 else 0) }
        helper.writableDatabase.update("notes", values, "id = ?", arrayOf(noteId.toString()))
    }

    override fun deleteNote(noteId: Long) {
        helper.writableDatabase.delete("notes", "id = ?", arrayOf(noteId.toString()))
    }

    override fun folders(): List<Folder> =
        helper.readableDatabase.query("folders", null, null, null, null, null, "name ASC, id ASC")
            .use { cursor ->
                generateSequence {
                    if (cursor.moveToNext()) Folder(cursor.getLong(0), cursor.getString(1)) else null
                }.toList()
            }

    override fun addFolder(name: String): Long {
        val values = ContentValues().apply { put("name", name) }
        return helper.writableDatabase.insertOrThrow("folders", null, values)
    }

    override fun moveToFolder(noteId: Long, folderId: Long?) {
        val values = ContentValues().apply {
            if (folderId == null) putNull("folder_id") else put("folder_id", folderId)
        }
        helper.writableDatabase.update("notes", values, "id = ?", arrayOf(noteId.toString()))
    }

    override fun close() {
        helper.close()
    }

    private fun Cursor.toNote(): Note = Note(
        id = getLong(getColumnIndexOrThrow("id")),
        title = getString(getColumnIndexOrThrow("title")),
        body = getString(getColumnIndexOrThrow("body")),
        createdAt = getLong(getColumnIndexOrThrow("created_at")),
        pinned = getInt(getColumnIndexOrThrow("pinned")) != 0,
        folderId = getColumnIndexOrThrow("folder_id").let { if (isNull(it)) null else getLong(it) },
    )
}
