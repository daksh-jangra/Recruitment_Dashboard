# HR acceptance checklist

A step-by-step check that the HR screen does what HR needs, written for the
HR team. Work down the list in order. For each step, do what the "Do this"
column says, then compare the screen with "You should see". Mark **Pass** or
**Fail**; if something looks wrong or confusing, write a short note.

Use **fake data only**: made-up names, test phone numbers and sample files.
Never use a real applicant's details for this check.

## Before you start

You need:

| What | Where (local test copy) | On staging |
|---|---|---|
| The application form | http://127.0.0.1:8080 (Careers page, "Apply Now") | the staging website |
| The HR screen | http://127.0.0.1:8090/hiring | the staging HR address |
| The test inbox (all emails land here) | http://127.0.0.1:8025 | the test inbox you were given |

And four test accounts, one for each role:

| Role | Who uses it in real life | Short name below |
|---|---|---|
| HR Admin | HR | **Admin** |
| HR Manager | The Boss and the admin manager | **Manager** |
| Interviewer | The interview taker | **Interviewer** |
| Auditor | Nobody yet (read-only checks) | **Auditor** |

Use a separate browser window (or a private window) for each account, so
you can switch between them without signing out.

Some steps need a short wait (an interview has to start before it can be
decided). Those steps say so.

---

## A. Signing in

| # | Do this | You should see | Pass / Fail | Notes |
|---|---|---|---|---|
| A1 | Go to the HR screen. | The sign-in page with the Sequoia logo. | | |
| A2 | Sign in as **Admin** with the right password. | A box asking for a 6-digit code. An email with the code arrives in the inbox. | | |
| A3 | Type the code. | The HR screen's Home page, with your name. | | |
| A4 | Sign in again, but type a wrong code. | An error. You are not let in. | | |
| A5 | Sign in with a wrong password. | An error. No code is sent. | | |
| A6 | Use a code more than 5 minutes old. | The code is refused. | | |

## B. An application arrives

| # | Do this | You should see | Pass / Fail | Notes |
|---|---|---|---|---|
| B1 | On the website, open a job and press "Apply Now". | The application form, with the job already chosen. | | |
| B2 | Fill in the form with fake details, attach a CV (PDF) and a photo, tick the declaration and send it. | A "thank you" page with a reference number (for example SQF-261208-...). | | |
| B3 | Check the inbox. | An "application received" email to the applicant from **Sequoia HR**, with the job and the reference number. No phone number, address or salary in it. | | |
| B4 | As **Admin**, open Home. | The count of **New** for that job has gone up by one. | | |
| B5 | Send the **same** application again (same email, same job). | The website says thank you as usual, but no second application appears on the HR screen. The applicant gets an "already applied" email with their first reference number. | | |

## C. Home

| # | Do this | You should see | Pass / Fail | Notes |
|---|---|---|---|---|
| C1 | Look at **Applicants by job role**. | One row per job, with a count for each stage and a total. | | |
| C2 | Click a job name in the table. | The Applications list, filtered to that job. | | |
| C3 | Look at **Needs attention** and **Today's interviews**. | New applications waiting and today's interviews (if any). | | |
| C4 | Look at **Quick links**. | Your saved filters (empty until you save one, step D6). | | |

## D. The Applications list

| # | Do this | You should see | Pass / Fail | Notes |
|---|---|---|---|---|
| D1 | Click **Applications**. | Stage tabs with counts, and a list of applicants, 25 per page. | | |
| D2 | Type part of a name or a reference in **Search**. | Only matching applicants. | | |
| D3 | Choose a **Job role**, **Teaching qualifications** (CTET, B.Ed., Both), **Experience (years)** min and max, **Applied** (for example "This week") and **Talent pool**. | The list narrows each time, and each choice shows as a tag above the list. **Clear all** brings everything back. | | |
| D4 | Click a column heading (Reference, Name, Job role, Stage, Experience), then click it again. | The list re-sorts, then sorts the other way. | | |
| D5 | Use **Next** and **Previous** at the bottom (needs over 25 applicants). | The next and earlier pages, with "Showing 26-50 of ...". | | |
| D6 | Set some filters, press **Save this filter**, type a name and press **Save filter**. | It appears in the **Saved filters** list and in Home's **Quick links**. | | |

## E. The applicant page

| # | Do this | You should see | Pass / Fail | Notes |
|---|---|---|---|---|
| E1 | Open the new applicant from step B2. | The stage changes from **New** to **Under review** by itself, and the History says who opened it. | | |
| E2 | Look at the page. | Sections: Candidate, Qualifications, Experience, Salary and notice period, Documents, Declaration, Notes, History. Phone, email and address are hidden. | | |
| E3 | Look at **Personal details** on the applicant page. | Date of birth, mobile, father's or husband's name and address show straight away (no Reveal button). The History shows "Personal details viewed" with your name, once per day however often you open the page. | | |
| E4 | Open the CV under **Documents**. | The file opens inside the HR screen, with a list of the other documents on the left and a **Download** button. The History shows "Document opened". | | |
| E5 | Open the **Application record** (PDF). | A short A4 summary (one or two pages) with date of birth, mobile and address masked. | | |
| E6 | Press **Standard CV**, then **Print or save as PDF**. | A clean CV in the school's format: experience, education, CTET and B.Ed., salary. It shows initials, not the photo (on purpose). The print window opens. | | |
| E7 | Add a note and press **Add note**. | The note appears with your name and the time. | | |
| E8 | Open an applicant **from the Applications list**, then use **Previous / Next** at the top. | The next and earlier applicant in that list, with "2 of 4 in your list". | | |
| E9 | Apply again with the same email for a **different** job. Open either application. | "Also applied for" shows the other job. | | |

## F. The main path: from Under review to Joined

| # | Do this | You should see | Pass / Fail | Notes |
|---|---|---|---|---|
| F1 | On an applicant in **Under review**, press **Shortlist**. Leave the email box ticked and confirm. | Stage: **Shortlisted**. A "shortlisted" email arrives for the applicant. | | |
| F2 | Press **Schedule interview**. | The schedule form, with the candidate chosen. The **Round** list fits the job (Academics: Demo class, Panel; Sports: Skill trial, Panel; Technology: Technical, Panel; Operations: Panel). | | |
| F3 | Try a start time that has already passed. | It is refused: "The start time has already passed". | | |
| F4 | Pick today, starting in about 5 minutes, tick **Interviewer** and **Manager** under Interviewers, add a place, and press **Schedule and send**. | "Interview scheduled. Invitations are on their way." Stage: **Interview**. Invitations (with a calendar file) arrive for the applicant and each panel member. The applicant's has no panel names. **Admin** (not on the panel) gets an "HR notice: interview scheduled" email, with no calendar file. | | |
| F5 | As **Interviewer**, open **Interviews**. | The interview under **Upcoming**. | | |
| F6 | As **Interviewer**, open the candidate. | Qualifications, experience, CV and certificates. **No** email, phone, salary, photo, notes, experience letters or Class X row. A line saying when your access ends. | | |
| F7 | Once the interview's start time has passed, give each skill 1 to 5, choose **Recommend**, add a comment and press **Send feedback**. | "Thank you. Your feedback ... has been sent." The form goes away, so it cannot be sent twice. | | |
| F8 | As **Manager** (also on the panel), open **Interviews**, press **Give feedback** and send it too. | Once everyone has given feedback, the interview moves to **Waiting for decision**, showing each person's score and comment. | | |
| F9 | As **Admin**, open **Interviews**, find the candidate under **Waiting for your decision**, press **Select** and then **OK**. | "... is now Selected." Stage: **Selected**. | | |
| F10 | On the applicant page, press **Offer sent**. Leave the email ticked. | Stage: **Offer sent**. An "offer" email arrives (no salary in it). | | |
| F11 | Press **Joined**. | Stage: **Joined**. No more stage buttons. | | |

## G. The other paths

| # | Do this | You should see | Pass / Fail | Notes |
|---|---|---|---|---|
| G1 | On another applicant, press **Reject**. Choose a reason, leave the email ticked, confirm. | Stage: **Rejected**. The "not selected" email is **not** sent straight away; it waits 2 hours. | | |
| G2 | Choose the reason **Other** with no details. | It asks you to write the details. | | |
| G3 | As **Admin**, press **Undo rejection** and give a reason, within the 2 hours. | The applicant goes back to the earlier stage. The waiting email is never sent. | | |
| G4 | Press **On hold** and confirm. | Stage: **On hold**. A **Back to ...** button appears. | | |
| G5 | Press **Back to ...**. | The applicant returns to the stage before On hold. | | |
| G6 | Schedule an interview, then on **Interviews** press **Cancel** and **Cancel interview**. | "Interview cancelled. Everyone invited has been told." The applicant and the panel get a cancellation email. Every HR Admin not on the panel gets "HR notice: interview cancelled". | | |
| G7 | After a round's feedback is in, press **Next round** under **Waiting for your decision**. | The schedule form opens with the candidate already chosen. Pick the next round (for example Panel). | | |

## H. What each role can and cannot do

| # | Do this | You should see | Pass / Fail | Notes |
|---|---|---|---|---|
| H1 | As **Manager**, look at the menu. | Home, Applications, Interviews, Audit log. **No Settings**. | | |
| H2 | As **Manager**, open a rejected applicant. | **No Undo rejection** button (only HR Admin can undo). | | |
| H3 | As **Interviewer**, look at the menu. | **Interviews only**. Only their own candidates. | | |
| H4 | As **Interviewer**, type the Applications address by hand. | A "Not available" page with a "Go to My interviews" button. | | |
| H5 | As **Auditor**, open an applicant. | No personal details, no salary, no stage buttons. Uploaded documents are listed but cannot be opened; only the masked application record opens. | | |
| H6 | As **Auditor**, open the Standard CV. | No salary on it. | | |
| H7 | As any HR account, go to the back office address (`/app`). | A "Not available" page saying it is only for the system administrator, with a "Go to Sequoia HR" link. | | |

## I. Audit log

| # | Do this | You should see | Pass / Fail | Notes |
|---|---|---|---|---|
| I1 | As **Admin**, open **Audit log**. | Sign-ins, personal details viewed, document views, stage moves, notes, interviews and emails from the steps above. Applicants appear by reference number only. | | |
| I2 | Filter by **Person**, **Action**, **Reference** and dates. | The list narrows. | | |
| I3 | Look for a way to change or delete an entry. | There is none. | | |

## J. Settings (HR Admin only)

| # | Do this | You should see | Pass / Fail | Notes |
|---|---|---|---|---|
| J1 | Open **Settings**. | The HR team list: name, email, role, email code on, last sign-in. | | |
| J2 | Look at **Clearing out old applications**. | What will be deleted tonight (if anything), and undecided applications older than 12 months. | | |
| J3 | Under **Delete an application on request**, type a test reference, choose a reason, press **Find application**, type the reference again and press **Delete permanently**. | "... was deleted." The application is gone from every list. **Deleted applications** shows the reference, why and who, and no name. | | |

---

## Sign-off

| | Name | Date | All steps passed? |
|---|---|---|---|
| HR | | | |
| HR Manager | | | |

Write down any step that failed, or anything that was confusing even if it
passed. Those go to the person maintaining the system before go-live.
