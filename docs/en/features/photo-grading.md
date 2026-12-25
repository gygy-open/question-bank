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

If a page was collected for the wrong student, open the **⋯** menu on that page and choose **Move to Another Student…**.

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
