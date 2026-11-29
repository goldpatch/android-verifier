package dev.goldpatch.notes.data

data class Note(
    val id: Long,
    val title: String,
    val body: String,
    val createdAt: Long,
    val pinned: Boolean,
    val folderId: Long?,
)

data class Folder(
    val id: Long,
    val name: String,
)
