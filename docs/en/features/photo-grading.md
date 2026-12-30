# Collect and Grade by Photo

Photograph each student's answer sheet with your phone, then grade question by question on your computer. The phone doesn't have to sign in. You can grade everything yourself, or let AI suggest scores first and confirm them in one click.

## Before You Start

Your phone must be able to reach QuestionBank on your computer:

- **Desktop edition**: turn on [LAN Sharing](/en/desktop/lan-sharing) from the tray menu, and connect the phone and computer to the same network.
- **Server edition**: open the page on your computer using a LAN address or domain name, not `localhost`.

## Collect

1. Open a homework or exam and click **Collect by Photo** to show a QR code.
2. Scan it with your phone and pick a student from the list.
3. Take one photo per page, then tap **Done, Next Student** to jump to the next student who hasn't been collected.

To stop for now, tap **Done, Back to List**. The student still counts as collected, and you can close the page. Scan the code again while it's valid to continue from the list. If you only tap the back arrow, the student stays incomplete and AI won't start reading.

Your computer shows live progress. Each student can have up to 12 pages. If a photo fails to upload, tap the retry button on that photo.

::: warning Don't share the QR code
Anyone who scans it can see the student list for this homework or exam and upload photos, but can't see scores. The code expires after 12 hours, or immediately when you click **Stop Collecting**.
:::

## Grade

Click **Grade** on the homework or exam page. Students are listed on the left, answer sheet photos are in the middle, and scores are on the right. Scores save automatically, and you can enter them even without photos.

The answer key is shown under each question. Click **Full Question** to see the full question, options, and explanation.

| Key | Action |
|------|------|
| `Enter` | Next question, or next student from the last question |
| `↑` / `↓` | Previous / next question |
| `Esc` | Restore the original score |

If a page was collected for the wrong student, open the **⋯** menu on that page and choose **Move to Another Student…**. If a whole set is under the wrong name, use **Reassign All Photos…** from the **⋯** menu at the top right; two students can be swapped. If everything from one student onward is off by one, use **Shift Photos…**: it only moves photos into an empty slot and lists who gets what before doing it. Scores don't move with the photos, so check them.

## Collect a Whole Stack

For tests and quizzes you usually collect all the papers first and photograph or scan them afterwards. You don't need to pick students one by one: upload the whole stack, then split it between students.

**Upload**

- **Scanner**: scan to PDF or images, open the homework or exam, click the arrow next to **Collect by Photo**, and choose **Upload Answer Stack…**. A file can be up to 95 MB and 600 pages.
- **Phone**: photograph the whole stack in order with the camera app, scan the collection QR code, tap **Upload Stack** on the student list, and select all the photos from your library. Afterwards, delete them from your phone.

**Review**

Uploading opens the review page. **Nothing is collected until you confirm**, so you can leave and come back.

1. Enter the number of pages per student and click **Split**. If someone has an extra or missing page, open the **⋯** menu on that page and choose **Split from Here** or **Merge with Previous Set**, then click **Re-split from Here**.
2. Click **Fill Names in Roster Order**, choose whose sheet comes first and whether the stack is in forward or reverse order. The roster is sorted by class and student number, and absent, excused, and not-submitted students are skipped. If someone didn't hand in, select that set and click **… didn't hand in: shift names from here**.
3. Check the name on each first page and press Enter if it's right. You can change it from the roster on the right at any time.
4. Click **Confirm Collection**. The dialog shows who the first and last sets belong to, so you can catch an off-by-one mistake. For students who already have photos, choose whether to append or replace.

If a single-sided scanner scanned all fronts first and then all backs, choose **Merge Fronts and Backs…** from the **⋯** menu first. Pages that look blank are collected by default, and you can exclude them all at once.

| Key | Action |
|------|------|
| `↑` / `↓` | Previous / next set |
| `←` / `→` | Move between pages of a set |
| `Enter` | This set is right, go to the next |
| `S` | Choose a student |
| `D` | Split or merge |
| `R` | Rotate |
| `Space` | Zoom |
| `Delete` / `Shift+Delete` | Exclude or restore this page / set |
| `P` | Next set needing attention |
| `⌘/Ctrl+Enter` | Confirm collection |

**Read names with AI**

If the header has a name or student number, click **Read Names with AI** to pre-fill, then check the results. Unreadable, duplicate, or unmatched names are left empty. When downloading the paper, tick **Add name and student ID fields to the header** for better recognition.

::: warning Photos are sent to the AI service
Before you click **Start Reading Names**, you're told which service receives how many pages. The student list is not sent.
:::

## When a Student Didn't Take Part or Submit

Mark the student as **Not Submitted**, **Absent**, or **Excused**, either with the attendance status at the top right of the grading page or in the student list on the homework or exam page. You can then click **Finish Grading** without scoring them, and they don't count toward averages, statistics, or learning profiles.

You can also mark students who already have scores. The scores are kept but not counted, and mistakes from this homework or exam are removed from the mistake book. Changing back to **Present** restores everything. If a **Not Submitted** student hands in work later, just photograph it as usual and the status changes back to **Present** automatically. Attendance can't be changed after grading is finished unless you reopen it.

## AI Grading

AI only suggests scores. **They don't count until you confirm them.** Before you start, add a model that supports images in the AI settings.

1. Turn on AI grading below the QR code, or click **AI Grading** on the grading page.
2. Collect answer sheets as usual. Each student's sheet is read in the background as soon as you finish photographing it.
3. On the grading page, handle the questions marked for review, then click **Confirm Read Answers** to apply the remaining suggestions at once.

You don't have to wait for the whole class: collect a batch, confirm it, then keep collecting. Confirmation only covers answer sheets that have been read, and confirmed scores are never written twice. If you add a missed page later, the sheet is read again and only questions without a score are filled in. When every student is graded, click **Finish Grading** on the homework or exam page.

Choice, true/false, and matching questions are checked against the answer key by the program. Free-response questions are scored by AI against the reference answer and explanation, with a reason. These cases are never included in one-click confirmation and need your review: no answer found, unreadable, low AI confidence, a fill-in-the-blank answer that doesn't match the key, and questions without an answer key.

The top of the grading page shows how many answer sheets are being read, how many are queued, and how many are ahead of yours. The homework and exam list also shows which ones are being read and which are waiting for you. To stop, click **Stop Queue**: sheets that haven't started won't be read, finished results are kept, and you can continue later. Newly collected sheets are still read automatically, so turn off AI grading to stop completely.

If reading fails, the page tells you why and whether to retake the photo, read it again, or score by hand.

Scores you've already entered are never overwritten, and you can change confirmed scores at any time.

::: warning Photos are sent to the AI service
Answer sheet photos may show student names. AI grading is off by default and must be turned on for each homework or exam. Once you turn it off, photos are no longer sent.
:::

## Clear Answer Sheet Photos

Photos are kept until you delete them. After grading, open the **⋯** menu at the top right of the grading page and choose **Clear All Answer Sheet Photos…**. This can't be undone, but scores, the mistake book, and learning profiles are not affected.
