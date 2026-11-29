package dev.goldpatch.notes

import android.app.Application
import dev.goldpatch.notes.data.NotesRepository
import dev.goldpatch.notes.data.sqlite.NotesDbHelper
import dev.goldpatch.notes.data.sqlite.SqliteNotesRepository

/**
 * Owns the app's single storage object. Screens and tests reach storage only through
 * [repository]; [resetRepository] drops it so the next call builds a fresh one, which is how a
 * flag change or a test gets a clean start without restarting the process.
 */
open class NotesApp : Application() {

    val flags: FeatureFlags by lazy { FeatureFlags(this) }

    @Volatile
    private var repository: NotesRepository? = null

    fun repository(): NotesRepository =
        repository ?: synchronized(this) { repository ?: createRepository().also { repository = it } }

    fun resetRepository() {
        synchronized(this) {
            repository?.close()
            repository = null
        }
    }

    protected open fun createRepository(): NotesRepository =
        SqliteNotesRepository(NotesDbHelper(this))

    companion object {
        const val DATABASE_NAME = "notes.db"
    }
}
