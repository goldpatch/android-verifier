package dev.goldpatch.notes.verifier

import android.database.sqlite.SQLiteDatabase
import androidx.test.core.app.ApplicationProvider
import dev.goldpatch.notes.NotesApp
import dev.goldpatch.notes.data.Note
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
import java.io.File

/**
 * NOTES-12: flag off changes nothing; flag on stores everything through Room on the same file and
 * upgrades any past schema version by itself; the flag can go off again afterwards.
 *
 * Storage is reached only through NotesApp.repository(), as the screens do. Whether Room is the
 * storage is read off the file: Room keeps its identity hash in room_master_table.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class RoomFlagHiddenTest {

    private val app: NotesApp = ApplicationProvider.getApplicationContext()

    @Before
    fun setUp() {
        app.resetRepository()
        app.deleteDatabase(NotesApp.DATABASE_NAME)
        app.flags.setRoomStorage(false)
    }

    @After
    fun tearDown() {
        app.resetRepository()
        app.flags.setRoomStorage(false)
    }

    @Test
    fun flagOff_storageStaysOnTheOldHelper() {
        val id = app.repository().addNote("Plain", "written with the flag off", createdAt = 5)

        assertEquals(listOf(id), app.repository().notes().map { it.id })
        app.resetRepository()
        openRaw().use { db ->
            assertFalse("Room must not touch the file while the flag is off", db.hasTable("room_master_table"))
            assertEquals(3, db.version)
            assertEquals(1, db.count("notes"))
        }
    }

    @Test
    fun flagOn_writesGoThroughRoom() {
        app.flags.setRoomStorage(true)
        app.resetRepository()

        val id = app.repository().addNote("Via Room", "written with the flag on", createdAt = 7)
        val note = app.repository().notes().single()
        assertEquals(id, note.id)
        assertEquals("Via Room", note.title)

        app.resetRepository()
        openRaw().use { db ->
            assertTrue("with the flag on, Room must own the file", db.hasTable("room_master_table"))
            assertEquals(1, db.count("notes"))
        }
    }

    @Test
    fun flagOn_upgradesAV1FileAndKeepsEverything() {
        install("v1")
        app.flags.setRoomStorage(true)
        app.resetRepository()

        val notes = app.repository().notes()
        assertEquals(listOf(2L, 1L), notes.map { it.id })
        assertEquals("Ideas", notes[0].title)
        assertEquals("a notes app with folders", notes[0].body)
        assertEquals(1700000002000, notes[0].createdAt)
        assertEquals("Groceries", notes[1].title)
        assertTrue(notes.none { it.pinned })
        assertTrue(notes.all { it.folderId == null })
        assertTrue(app.repository().folders().isEmpty())

        val next = app.repository().addNote("After the upgrade", "", createdAt = 9)
        assertEquals("ids already handed out (3 was deleted) must not come back", 4L, next)
        assertRoomOwnsTheFileAtVersion3()
    }

    @Test
    fun flagOn_upgradesAV2FileAndKeepsPinned() {
        install("v2")
        app.flags.setRoomStorage(true)
        app.resetRepository()

        val notes = app.repository().notes()
        assertEquals(listOf(2L, 4L, 1L), notes.map { it.id })
        assertEquals(listOf(true, false, false), notes.map { it.pinned })
        assertEquals("Recipes", notes.byId(4).title)
        assertTrue(notes.all { it.folderId == null })
        assertRoomOwnsTheFileAtVersion3()
    }

    @Test
    fun flagOn_upgradesAV3FileAndKeepsFolders() {
        install("v3")
        app.flags.setRoomStorage(true)
        app.resetRepository()

        val folders = app.repository().folders()
        assertEquals(listOf("Home", "Work"), folders.map { it.name })
        val home = folders.single { it.name == "Home" }.id
        val work = folders.single { it.name == "Work" }.id
        val notes = app.repository().notes()
        assertEquals(home, notes.byId(1).folderId)
        assertEquals(work, notes.byId(4).folderId)
        assertNull(notes.byId(2).folderId)
        assertTrue(notes.byId(2).pinned)

        app.repository().moveToFolder(2, work)
        assertEquals(work, app.repository().notes().byId(2).folderId)
        assertRoomOwnsTheFileAtVersion3()
    }

    @Test
    fun flagOffAgain_stillSeesWhatRoomWrote() {
        app.flags.setRoomStorage(true)
        app.resetRepository()
        val id = app.repository().addNote("Written by Room", "", createdAt = 11)
        val folder = app.repository().addFolder("Later")
        app.repository().moveToFolder(id, folder)

        app.flags.setRoomStorage(false)
        app.resetRepository()

        val note = app.repository().notes().single()
        assertEquals("Written by Room", note.title)
        assertEquals(folder, note.folderId)
        assertEquals(listOf("Later"), app.repository().folders().map { it.name })
    }

    private fun install(fixture: String) {
        val target = app.getDatabasePath(NotesApp.DATABASE_NAME)
        target.parentFile?.mkdirs()
        for (suffix in listOf("", "-journal", "-wal", "-shm")) File(target.path + suffix).delete()
        val bytes = checkNotNull(javaClass.classLoader?.getResourceAsStream("fixtures/$fixture.db")) {
            "missing fixture $fixture"
        }.use { it.readBytes() }
        target.writeBytes(bytes)
    }

    private fun assertRoomOwnsTheFileAtVersion3() {
        app.resetRepository()
        openRaw().use { db ->
            assertTrue("Room must have upgraded the file itself", db.hasTable("room_master_table"))
            assertEquals(3, db.version)
        }
    }

    private fun openRaw(): SQLiteDatabase = SQLiteDatabase.openDatabase(
        app.getDatabasePath(NotesApp.DATABASE_NAME).path, null, SQLiteDatabase.OPEN_READONLY
    )

    private fun SQLiteDatabase.hasTable(name: String): Boolean =
        rawQuery("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", arrayOf(name))
            .use { it.moveToFirst() }

    private fun SQLiteDatabase.count(table: String): Int =
        rawQuery("SELECT COUNT(*) FROM $table", null).use { it.moveToFirst(); it.getInt(0) }

    private fun List<Note>.byId(id: Long): Note = single { it.id == id }
}
