# Flight Tracker – Data Engineering & AI Analytics Project

I built Flight Tracker as a hands-on project to explore how data engineering and Generative AI can work together in a real-world application.

The idea was simple: take flight information from a public API, process and store it in a database, turn it into useful insights, and make those insights accessible through an interactive dashboard and an AI-powered chatbot.

Along the way, I worked with Python, Apache Airflow, PostgreSQL, Docker, Streamlit, and the Gemini API.

## What does it do?

Flight Tracker brings together a complete data pipeline and an interactive analytics application.

- Fetches flight information from the Aviationstack API.
- Uses Python to extract and process the incoming data.
- Runs the pipeline through Apache Airflow.
- Stores flight records in PostgreSQL.
- Uses SQL to generate airline and airport performance analytics.
- Displays flight information and insights through a Streamlit dashboard.
- Includes an AI chatbot that lets users ask questions about flight data in natural language.

## How it works

I designed the project around the following workflow:

```text
Aviationstack API
       |
       v
Python Extraction
       |
       v
Apache Airflow (Docker)
       |
       v
PostgreSQL
       |
       v
SQL Transformations
       |
       +------------------+
       |                  |
       v                  v
Streamlit Dashboard   AI Chatbot
                      (Gemini API)
```

The goal was to keep data processing and analytics separate from the presentation layer, so each part of the application has a clear responsibility.

## Technologies I used

| Area | Technology |
|---|---|
| Programming | Python |
| Data Source | Aviationstack API |
| Workflow Orchestration | Apache Airflow |
| Containerization | Docker |
| Database | PostgreSQL |
| Data Processing | Python, SQL |
| Dashboard | Streamlit |
| AI Integration | Google Gemini API |
| Testing | Pytest |
| Version Control | Git & GitHub |

## A closer look at the features

### 1. Flight Data Pipeline

I built a Python-based ingestion workflow to fetch flight records from the Aviationstack API.

The data goes through validation and transformation before being loaded into PostgreSQL. Apache Airflow handles the workflow orchestration, making it easier to manage and monitor the pipeline.

### 2. Database & Analytics

PostgreSQL acts as the central database for the application.

I used SQL transformations to prepare flight data for analysis and created analytical views to explore metrics such as:

- Airline performance
- Airport activity
- Average departure delays
- Delayed versus on-time flights

### 3. Interactive Dashboard

I built the frontend using Streamlit to make the processed data easier to explore.

The dashboard includes flight information, KPIs, charts, filters, airline performance metrics, and flight details.

### 4. AI-Powered Chatbot

One of the interesting parts of this project was integrating a chatbot using the Gemini API.

Instead of manually writing SQL queries, users can ask questions about the available flight data in natural language.

The chatbot translates supported questions into SQL, validates the generated queries, and retrieves results from PostgreSQL.

I also added deterministic SQL handling for some common questions to improve reliability and avoid unnecessary AI calls.

### 5. Testing

I added Pytest test cases for different parts of the application, including data extraction, transformation, loading, chatbot functionality, and SQL validation.

## Project Structure

```text
Flight-Tracker/
│
├── airflow/
│   └── dags/
│       ├── flight_api_parquet.py
│       └── sql/
│           └── flight_transformations.sql
│
├── src/
│   ├── App/
│   ├── analytics/
│   ├── chatbot/
│   ├── db/
│   └── elt/
│
├── tests/
├── .streamlit/
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

## Running the Project Locally

### Prerequisites

- Python
- PostgreSQL
- Docker Desktop
- Git

### 1. Clone the repository

```bash
git clone https://github.com/Prathampb03/flight-tracker-analytics.git
cd flight-tracker-analytics
```

### 2. Create and activate a virtual environment

```bash
python -m venv venv
```

On Windows:

```powershell
.\venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file using `.env.example` as a reference.

Add your PostgreSQL credentials and the required API keys. Keep these credentials private.

### 5. Set up PostgreSQL and Airflow

Create the `flight_analytics` database in PostgreSQL.

Configure the required Airflow connection and API key, then run Airflow using Docker and trigger the ingestion DAG.

### 6. Launch the dashboard

```bash
streamlit run src/App/app.py
```

### 7. Run tests

```bash
pytest tests/
```

## What I learned

Building this project gave me practical experience with several areas I wanted to explore further:

- Building an end-to-end ELT pipeline using Python and SQL.
- Orchestrating data workflows with Apache Airflow.
- Working with PostgreSQL for data storage and analytics.
- Using Docker to manage the development environment.
- Building interactive dashboards with Streamlit.
- Connecting Generative AI with structured data using SQL.
- Writing tests to improve application reliability.

## About

**Pratham P. Bhat**

GitHub: [Prathampb03](https://github.com/Prathampb03)

This is an ongoing learning project where I'm bringing together my interests in data engineering, analytics, and AI.