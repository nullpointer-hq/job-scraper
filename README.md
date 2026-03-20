# job-scraper

Scrapes remote job listings from RemoteOK and exports them to a CSV file.
Optionally filter by keyword.

## Setup

```bash
pip install requests
```

## Usage

```bash
# all jobs
python scraper.py

# filter by keyword
python scraper.py python
python scraper.py "data analyst"
```

Output is a CSV file named `jobs_<keyword>_<date>.csv` with these columns:

| column | description |
|--------|-------------|
| position | job title |
| company | company name |
| location | remote or region |
| url | link to the listing |
| date | date posted |

## Example output

```
position,company,location,url,date
Python Developer,Acme Corp,Anywhere,https://remoteok.com/remote-jobs/123,2024-03-01
```
