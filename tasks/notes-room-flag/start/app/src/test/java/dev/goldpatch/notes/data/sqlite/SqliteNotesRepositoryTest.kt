package dev.goldpatch.notes.data.sqlite

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import dev.goldpatch.notes.NotesApp
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class SqliteNotesRepositoryTest {

    private val context: Context = ApplicationProvider.getApplicationContext()
    private lateinit var repository: SqliteNotesRepository

    @Before
    fun setUp() {
        context.deleteDatabase(NotesApp.DATABASE_NAME)
        repository = SqliteNotesRepository(NotesDbHelper(context))
    }

    @After
    fun tearDown() {
        repository.close()
    }

    @Test
    fun addNote_appearsInNotes() {
        val id = repository.addNote("Groceries", "milk, eggs", createdAt = 100)

        val notes = repository.notes()
        assertEquals(1, notes.size)
        assertEquals(id, notes[0].id)
        assertEquals("Groceries", notes[0].title)
        assertEquals("milk, eggs", notes[0].body)
        assertEquals(100, notes[0].createdAt)
        assertFalse(notes[0].pinned)
        assertNull(notes[0].folderId)
    }

    @Test
    fun notes_pinnedFirstThenNewest() {
        val old = repository.addNote("Old", "", createdAt = 1)
        val newer = repository.addNote("Newer", "", createdAt = 2)
        val pinnedOld = repository.addNote("Pinned", "", createdAt = 0)
        repository.setPinned(pinnedOld, true)

        assertEquals(listOf(pinnedOld, newer, old), repository.notes().map { it.id })
    }

    @Test
    fun setPinned_canBeUndone() {
        val id = repository.addNote("A", "")
        repository.setPinned(id, true)
        assertTrue(repository.notes().single().pinned)

        repository.setPinned(id, false)
        assertFalse(repository.notes().single().pinned)
    }

    @Test
    fun deleteNote_removesOnlyThatNote() {
        val keep = repository.addNote("Keep", "")
        val drop = repository.addNote("Drop", "")

        repository.deleteNote(drop)

        assertEquals(listOf(keep), repository.notes().map { it.id })
    }

    @Test
    fun deletedIdsAreNeverReused() {
        repository.addNote("First", "")
        val second = repository.addNote("Second", "")
        repository.deleteNote(second)

        val third = repository.addNote("Third", "")

        assertTrue("new id $third must be above the deleted $second", third > second)
    }

    @Test
    fun folders_sortedByName() {
        repository.addFolder("Work")
        repository.addFolder("Home")

        assertEquals(listOf("Home", "Work"), repository.folders().map { it.name })
    }

    @Test
    fun moveToFolder_andBackOut() {
        val note = repository.addNote("A", "")
        val folder = repository.addFolder("Work")

        repository.moveToFolder(note, folder)
        assertEquals(folder, repository.notes().single().folderId)

        repository.moveToFolder(note, null)
        assertNull(repository.notes().single().folderId)
    }
}
