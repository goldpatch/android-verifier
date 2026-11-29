package dev.goldpatch.notes.ui

import android.app.Activity
import android.os.Bundle
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.ListView
import dev.goldpatch.notes.NotesApp
import dev.goldpatch.notes.R
import dev.goldpatch.notes.data.Note

class MainActivity : Activity() {

    private lateinit var adapter: ArrayAdapter<String>

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        adapter = ArrayAdapter(this, android.R.layout.simple_list_item_1, mutableListOf())
        findViewById<ListView>(R.id.list).adapter = adapter
        val title = findViewById<EditText>(R.id.title)
        val body = findViewById<EditText>(R.id.body)
        findViewById<Button>(R.id.add).setOnClickListener {
            val text = title.text.toString().trim()
            if (text.isEmpty()) return@setOnClickListener
            repository().addNote(text, body.text.toString())
            title.text.clear()
            body.text.clear()
            refresh()
        }
    }

    override fun onResume() {
        super.onResume()
        refresh()
    }

    private fun refresh() {
        adapter.clear()
        adapter.addAll(repository().notes().map { it.label() })
    }

    private fun repository() = (application as NotesApp).repository()

    private fun Note.label(): String =
        (if (pinned) getString(R.string.pinned_marker) + " " else "") + title
}
