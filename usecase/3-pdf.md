# 3. PDF: read a bill, and a page that is only a picture

**Shows:** papers that come as PDF can be read alone, in Hindi and English, even when they are scans.

**Uses:** [`3 Bill.pdf`](files/3%20Bill.pdf) and [`4 Scanned report.pdf`](files/4%20Scanned%20report.pdf), in Chrome.
First [get to the practice folder](README.md#start-every-script-like-this).

## The bill

| Step | Press | You hear |
| --- | --- | --- |
| 1 | **3**, then **Enter** | It starts by itself: "Electricity bill notice. Dear customer, your bill for December is ready." |
| 2 | Wait | The Hindi line, then the amounts |
| 3 | **Control** | It stops |
| 4 | **Control+Home** | "heading level 2, Electricity bill notice" |
| 5 | **Down arrow**, one line at a time | "कृपया 15 जनवरी से पहले भुगतान करें।", "Amount due", "December 185 ₹1,280" |
| 6 | **K** | "Pay now, link". Do not press Enter: it goes to an example page |
| 7 | **Alt+F4** | Back in the practice folder |

## The scanned page

| Step | Press | You hear |
| --- | --- | --- |
| 1 | **4**, then **Enter** | "This PDF is inaccessible. Text extracted…", then "Hospital report. Patient: Ravi Kumar" |
| 2 | **Control**, then **Control+Home** | "Start of extracted text, Hospital" |
| 3 | **Down arrow** three times | "report", "Patient: Ravi Kumar", "Blood sugar is normal." |
| 4 | **Alt+F4** | Back in the practice folder |

**Say to people:** "The hospital scanned this page. It is a photo with no text in it, and I can still read my own report."

**If it goes wrong**

- "Couldn't download text extraction files": connect to the internet, wait a minute, and open the page again.
- It opens in another program: make Chrome the default for `.pdf`.
- A real report may have mistakes in the text. Chrome guesses it from the picture, so check important numbers with somebody.
