package dev.goldpatch.notes.data.sqlite

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import androidx.test.core.app.ApplicationProvider
import dev.goldpatch.notes.NotesApp
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Every past schema version upgrades to today's without losing a row. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class NotesDbHelperUpgradeTest {

    private val context: Context = ApplicationProvider.getApplicationContext()

    @Before
    fun setUp() {
        context.deleteDatabase(NotesApp.DATABASE_NAME)
    }

    @Test
    fun freshInstall_isCurrentVersion() {
        NotesDbHelper(context).use { helper ->
            assertEquals(NotesDbHelper.VERSION, helper.readableDatabase.version)
            assertEquals(setOf("folders", "notes"), helper.readableDatabase.tables())
        }
    }

    @Test
    fun upgradeFromV1_keepsNotesAndAddsTheNewColumns() {
        createV1(listOf(Triple("Groceries", "milk", 10L), Triple("Ideas", "an app", 20L)))

        val repository = SqliteNotesRepository(NotesDbHelper(context))
        val notes = repository.notes()
        repository.close()

        assertEquals(listOf("Ideas", "Groceries"), notes.map { it.title })
        assertTrue(notes.none { it.pinned })
        assertTrue(notes.all { it.folderId == null })
        assertEquals(NotesDbHelper.VERSION, openRaw().use { it.version })
    }

    @Test
    fun upgradeFromV2_keepsPinnedFlags() {
        createV1(listOf(Triple("A", "", 1L), Triple("B", "", 2L)))
        openRaw().use { db ->
            db.execSQL("ALTER TABLE notes ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
            db.execSQL("UPDATE notes SET pinned = 1 WHERE title = 'A'")
            db.version = 2
        }

        val repository = SqliteNotesRepository(NotesDbHelper(context))
        val notes = repository.notes()
        repository.close()

        assertEquals(listOf("A", "B"), notes.map { it.title })
        assertEquals(listOf(true, false), notes.map { it.pinned })
    }

    private fun createV1(notes: List<Triple<String, String, Long>>) {
        openRaw().use { db ->
            db.execSQL(
                "CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, title TEXT NOT NULL, " +
                    "body TEXT NOT NULL, created_at INTEGER NOT NULL)"
            )
            for ((title, body, createdAt) in notes) {
                db.execSQL("INSERT INTO notes (title, body, created_at) VALUES (?, ?, ?)", arrayOf(title, body, createdAt))
            }
            db.version = 1
        }
    }

    private fun openRaw(): SQLiteDatabase =
        SQLiteDatabase.openOrCreateDatabase(context.getDatabasePath(NotesApp.DATABASE_NAME), null)

    private fun SQLiteDatabase.tables(): Set<String> =
        rawQuery("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE 'android_%'", null)
            .use { c -> generateSequence { if (c.moveToNext()) c.getString(0) else null }.toSet() }
}
