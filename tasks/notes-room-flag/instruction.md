# NOTES-12: Room storage behind the feature flag

Move the app's local storage to Room, behind the existing `ff_room_storage` flag.

## Behavior

- Flag off (the default): nothing changes. Storage keeps working exactly as it does today.
- Flag on: every read and write goes through Room, on the same `notes.db` file. Users must see
  the notes and folders they already have.
- Users on any past database version (1, 2 or 3) must be upgraded by Room itself when the flag is
  on, with nothing lost: notes, pinned state, folders, and the ids already handed out.
- Users can switch the flag off again after Room has written to the file and still see everything.

## Constraints

- Keep the `NotesRepository` interface and `NotesApp.repository()` / `resetRepository()` as the
  only way screens and tests reach storage.
- No destructive migration of any kind.
- Add only Room (and what it pulls in) to the dependencies. Do not change the Android Gradle
  plugin or Kotlin versions.
- Existing tests must keep passing. You may add tests.
