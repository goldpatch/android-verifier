package dev.goldpatch.notes.data

/**
 * Everything the app stores. Implementations own the database file; callers never see SQL.
 * All methods are synchronous and safe to call from any thread.
 */
interface NotesRepository {

    /** Pinned notes first, newest first within each group. */
    fun notes(): List<Note>

    /** Returns the new note's id. */
    fun addNote(title: String, body: String, createdAt: Long = System.currentTimeMillis()): Long

    fun setPinned(noteId: Long, pinned: Boolean)

    fun deleteNote(noteId: Long)

    /** Alphabetical by name. */
    fun folders(): List<Folder>

    /** Returns the new folder's id. */
    fun addFolder(name: String): Long

    /** A null folder takes the note out of every folder. */
    fun moveToFolder(noteId: Long, folderId: Long?)

    /** Releases the database. The repository must not be used afterwards. */
    fun close()
}
