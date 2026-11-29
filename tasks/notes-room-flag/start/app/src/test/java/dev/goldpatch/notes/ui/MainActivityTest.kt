package dev.goldpatch.notes.ui

import android.widget.Button
import android.widget.EditText
import android.widget.ListView
import androidx.test.core.app.ApplicationProvider
import dev.goldpatch.notes.NotesApp
import dev.goldpatch.notes.R
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class MainActivityTest {

    private val app: NotesApp = ApplicationProvider.getApplicationContext()

    @Before
    fun setUp() {
        app.deleteDatabase(NotesApp.DATABASE_NAME)
        app.resetRepository()
    }

    @After
    fun tearDown() {
        app.resetRepository()
    }

    @Test
    fun showsExistingNotes_pinnedMarked() {
        val pinned = app.repository().addNote("Pinned one", "", createdAt = 1)
        app.repository().addNote("Plain one", "", createdAt = 2)
        app.repository().setPinned(pinned, true)

        val activity = Robolectric.buildActivity(MainActivity::class.java).setup().get()

        assertEquals(listOf("[pinned] Pinned one", "Plain one"), activity.listedTitles())
    }

    @Test
    fun addButton_storesTheNoteAndClearsTheForm() {
        val activity = Robolectric.buildActivity(MainActivity::class.java).setup().get()
        activity.findViewById<EditText>(R.id.title).setText("New note")
        activity.findViewById<EditText>(R.id.body).setText("Some text")

        activity.findViewById<Button>(R.id.add).performClick()

        assertEquals(listOf("New note"), activity.listedTitles())
        assertEquals("", activity.findViewById<EditText>(R.id.title).text.toString())
        assertEquals("Some text", app.repository().notes().single().body)
    }

    private fun MainActivity.listedTitles(): List<String> {
        val adapter = findViewById<ListView>(R.id.list).adapter
        return (0 until adapter.count).map { adapter.getItem(it) as String }
    }
}
