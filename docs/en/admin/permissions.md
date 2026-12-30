# Permissions & Roles

The system uses a **two-level permission model**: a global Super Administrator, plus scoped roles granted per **question bank**. For non-administrators, all access to questions comes from question bank membership — a user who hasn't been granted any question bank can't see any question bank content.

## Two-Level Model

### Level 1 · Global Role

- **Super Administrator** (`is_superuser`): not restricted by any question bank or visibility rule. Can manage users, system settings, AI configuration, and all content in every question bank. Only Super Administrators can create / edit / delete **question banks** themselves.

### Level 2 · Question Bank Roles

Granted to teachers bank by bank under **Question Banks → Manage Members**:

| Role | Description |
|------|------|
| **Viewer** | Can only view the bank's questions, knowledge points, and tags; cannot make changes |
| **Editor** | Can create / edit / delete questions, knowledge points and tags in the bank |
| **Manager** | Everything an Editor can do, plus manage the bank's **members** and tag categories, and bulk-import tags |

A teacher can be granted **multiple question banks**, with a different role in each.

## Capability Matrix

| Capability | Super Administrator | Manager | Editor | Viewer |
|------|:---------:|:---------:|:-----:|:----:|
| View the bank's questions / knowledge points / tags | ✅ All banks | ✅ Own bank | ✅ Own bank | ✅ Own bank |
| Create / edit questions | ✅ | ✅ | ✅ | ❌ |
| Create / edit / delete knowledge points and tags | ✅ | ✅ Own bank | ✅ Own bank | ❌ |
| Manage tag categories / bulk-import tags | ✅ | ✅ Own bank | ❌ | ❌ |
| Manage question bank members (assign roles) | ✅ | ✅ Own bank | ❌ | ❌ |
| Create / edit / delete **question banks** | ✅ | ❌ | ❌ | ❌ |
| Rebuild knowledge point vectors / import | ✅ | ❌ | ❌ | ❌ |
| Users / system settings / AI configuration / audit logs | ✅ | ❌ | ❌ | ❌ |

> Question banks a user hasn't been granted are completely invisible to them — they don't appear in lists, search, exports, or even AI Assistant retrieval.

## Assigning Roles

::: tip Who Can Assign
Super Administrators can assign members to any question bank; **Managers** can assign members within the banks they manage.
:::

1. Go to **Settings → Question Banks** (visible only to Super Administrators and Managers).
2. On the target bank's row, click **Manage Members**.
3. Choose a teacher and a role (Viewer / Editor / Manager), then click **Add**. You can change an existing member's role or remove them at any time.

## Teams

Compositions, classes, homework and scores don't belong to a question bank; they belong to **you** or to a **team**. There are two kinds of team:

- **Question bank shared team**: created automatically for a question bank; its members and roles follow the bank's members. Convert it to a standalone team to manage members separately.
- **Standalone team**: create it and add members under **Settings → Team Management**.

Team roles are **Viewer**, **Editor** and **Administrator**.

## Classes, Homework and Scores

On the **Classes & Students** and **Homework & Exams** pages, personal data is visible only to you (and Super Administrators); team data follows the team role:

| Capability | Administrator | Editor | Viewer |
|------|:------:|:------:|:----:|
| View rosters, homework and exams, scores, insights, mistake books | ✅ | ✅ | ✅ |
| Enter and import scores, collect and grade answer sheets, change mistake status | ✅ | ✅ | ❌ |
| Assign homework and exams, maintain classes and students | ✅ | ✅ | ❌ |

::: warning A question bank role also opens up student data
- A team **Editor** can maintain **all** of the team's classes and students; there is no "only my own class" restriction.
- Rosters and scores created in a question bank shared team are visible to every member of that bank, including Viewers. To limit them to a few people, use a standalone team or your personal space.
:::

## Question Visibility: Public and Private

Each question has a visibility switch (set on the question edit page):

- **Public**: visible to all members of the question bank (default). Use it for everyday practice questions.
- **Private**: visible only to its creator. Suitable for questions **being written / adapted**, not yet finalized, or intended for an exam that others shouldn't see in advance.

::: warning Private questions can't go into compositions others can see
A composition freezes question content into itself. To prevent leaks, compositions owned by a team or with collaborators **cannot** contain private questions; compositions only you can see have no such restriction.
:::

## Composition Ownership and Sharing

Compositions are listed under **Mine**, a team, or **Shared with Me**.

| Capability | Owner | Editor | Viewer |
|------|:------:|:------:|:----:|
| View, export, view versions | ✅ | ✅ | ✅ |
| Edit, finalize, duplicate | ✅ | ✅ | ❌ |
| Delete and restore | ✅ | Team compositions only | ❌ |
| Add collaborators, transfer ownership | ✅ | ❌ | ❌ |

You own your personal compositions. For team compositions, team Administrators act as owners, and Editors and Viewers follow the columns of the same name.

- **Add collaborators**: share a single composition with a user or team; they find it under **Shared with Me**. Collaborators can't share it further.
- **Transfer ownership**: hand the composition, with its finalized versions and timeline, to a user or team.
- **Duplicate**: copy the current content and display settings into a target space; the original is unchanged, and version history and timeline are not copied.

When you duplicate, transfer or add a collaborator and the composition references private questions or materials, the action is blocked and the items are listed:

- All created by you: choose **Make Public and Continue** to finish the action;
- Includes private content created by others: remove it from the composition first, or ask its creator to change the visibility;
- The recipient lacks access to a question bank: grant it first, or remove those questions from the composition.

## When No Question Bank Is Assigned

If a teacher hasn't been granted any question bank yet, after signing in:

- The question bank selector in the sidebar shows **No question banks available · Contact an administrator for access.**;
- A banner at the top of the page tells them to contact an administrator;
- They are **not** prompted to create a question bank (creating banks is the administrator's job).

Once an administrator grants access under **Settings → Question Banks → Manage Members**, a refresh is all it takes to start using the system.

## Rollout and Migration Notes

When you first upgrade to a version with permissions:

- **Existing administrator accounts stay unchanged** and remain Super Administrators;
- Other existing users are neither demoted nor assigned question banks automatically — administrators should grant access in member management as needed;
- **All existing questions are marked Public**, so their visibility doesn't change.

::: tip Fresh Install
On a fresh install, the setup wizard creates the first account as a Super Administrator, who then creates question banks, creates teacher accounts, and grants access.
:::
