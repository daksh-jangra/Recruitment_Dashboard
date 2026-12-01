# Positions on the live Careers page

**Source:** https://seqfast.com/?page_id=55452, read on 2026-12-01 (public
page, read only).
**Status:** applied to the plugin on 2026-12-01 (version 0.3.0,
`wp-plugin/sqf-application-form/includes/class-sqf-config.php`), replacing the
9 SAMPLE jobs. HR still has to confirm the list and answer section 6; changes
are small edits to that file.

**Assumptions used until HR answers:** all 64 posts are open; the duplicate
Wrestling Assistant Coach is one post; Sales and Marketing, Executive
Assistant and Regional Manager are operations; the Illustrator is
technology; age is counted in completed years on the application date
("Below 40" = at most 39); academic, operations and technology posts use the
general 18–70; no "General application" option.

The page lists **65 entries: 64 different posts** ("Wrestling Assistant Coach"
appears twice). The page puts them under three headings: Academics, Sports and
Technology. Three posts under "Sports" look like operations roles (section 3).

## 1. Academics — 18 posts (page shows number of vacancies)

| Post | Vacancies | Proposed B.Ed./CTET |
| --- | --- | --- |
| PGT (Physical Education) | 4 | Required |
| PGT (Political Science) | 2 | Required |
| PGT (History) | 2 | Required |
| PGT (Commerce / Business Studies / Accountancy) | 3 | Required |
| PGT (Hindi) | 2 | Required |
| PGT (English) | 2 | Required |
| TGT (Drawing) | 3 | Required |
| TGT (Social Studies) | 2 | Required |
| TGT (Math) | 2 | Required |
| TGT (Science) | 2 | Required |
| TGT (Computer Science) | 2 | Required |
| TGT (Hindi) | 2 | Required |
| TGT (English) | 2 | Required |
| Yoga Teacher | 4 | Optional |
| Warden (Female) | 2 | Optional |
| Warden (Male) | 2 | Optional |
| Lab Assistant | 3 | Optional |
| Project Lead | 3 | Optional |

## 2. Sports — 36 posts

Age limits are copied from each post's summary ("Age Requirement - Below N").

| Group | Sports | Age limit on the page |
| --- | --- | --- |
| Head Coach (10) | Archery, Athletics, Badminton, Boxing, Lawn Tennis, Shooting, Swimming, Table Tennis, Weightlifting, Wrestling | Below 60 |
| Coach (10) | Archery, Athletics, Badminton, Boxing, Lawn Tennis, Shooting, Swimming, Table Tennis, Weightlifting, Wrestling | Below 45 |
| Assistant Coach (10) | Archery, Athletics, Badminton, Boxing, Lawn Tennis, Shooting, Swimming, Table Tennis, Weightlifting, Wrestling | Below 40 |

| Other sports post | Age limit on the page |
| --- | --- |
| Gym Instructor | Below 35 |
| Swimming Lifeguard | Below 35 |
| Strength & Conditioning Trainer | Below 35 |
| Sports Nutritionist | Below 45 |
| Physiotherapist | Below 45 |
| Multi-Tasking Staff (Grounds Man / Support Staff) | 18–25 |

B.Ed./CTET: hidden for all sports posts.

## 3. Listed under Sports, but look like operations — 3 posts

| Post | Age limit on the page |
| --- | --- |
| Sales and Marketing | None shown |
| Executive Assistants | None shown |
| Regional Managers | None shown |

## 4. Technology — 7 posts

Illustrator – Curriculum Development (Class 6–12), Java Developer, Dot Net
Core Developer, Angular Developer, Android Developer, React Native Developer,
iOS Developer. No age limits shown. B.Ed./CTET hidden.

## 5. What this changes in the form

1. **Per-post age limits.** The form uses 18–70 for every post (spec
   question 7). The page sets an upper limit for most sports posts and
   18–25 for Multi-Tasking Staff. Proposal: give each post its own minimum
   and maximum age and reject applicants outside it with a clear message
   ("This post is open to applicants below 40 years of age.").
2. **Long position list.** 64 posts in one drop-down is hard to scan,
   especially on a phone. Proposal: group the list by category
   (`<optgroup>`), and let each "Apply Now" link open the form with the post
   already selected (`?job=<id>` — the form already supports this).
3. **Category for the three operations-like posts** and for the Illustrator
   (technology, or academic since it is curriculum work?).

## 6. Questions for HR

1. Are all 64 posts currently open? Some may be old postings still on the
   page.
2. Is "Wrestling Assistant Coach" listed twice by mistake?
3. Are Sales and Marketing, Executive Assistants and Regional Managers
   operations posts? Is the Illustrator a technology post?
4. "Below 40": is age counted on the application date or on another cut-off
   date? Is it strictly under 40 (39 years and 364 days)?
5. Confirm B.Ed./CTET: required for every PGT and TGT post, optional for
   Yoga Teacher, Wardens, Lab Assistant and Project Lead.
6. Should academic posts also have age limits? None are shown on the page.
7. Should there be a "General application" option for people who do not fit
   a listed post?
8. The detailed eligibility rules (Category A/B, years of coaching
   experience, SAI/NIS diploma, medals) are on each post's own page. Should
   the form ask about them (for example, which category the applicant
   qualifies under), or leave that for HR to check from the CV?
