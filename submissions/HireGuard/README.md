# HireGuard DEPI submission

**Track**  Agentic AI and Generative AI System

HireGuard is a local QA lab for testing AI interviewers with synthetic data. It includes CrewAI orchestration, the adaptive V3 interviewer, run review, controlled comparisons, and PDF reports.

This folder is a self-contained submission of the CrewAI version of HireGuard. The repository's existing contract pack describes a separate implementation.

## Team

- Walid Ahmed Abdel Meguid (team lead)
- Mohmaed Islam Elshourbagy
- Rana Ehab Sakr
- Abdallah Ahmed Mohamed

## Submission files

| Material | Open |
| --- | --- |
| Proposal | [Project proposal](documentation/HireGuard_Project_Proposal.docx) |
| Technical report | [Project documentation](documentation/HireGuard_Project_Documentation.docx) |
| User manual | [HireGuard user manual](documentation/HireGuard_User_Manual.docx) |
| Project infographic | [One-slide infographic](documentation/HireGuard_Project_Infographic.png) |
| Presentation | [27-slide deck](documentation/HireGuard_Presentation.pptx) |
| Testing results | [Scenario comparison](documentation/HireGuard_Scenario_Comparison.md) |
| Sample report | [Synthetic V3 run PDF](documentation/HireGuard_Sample_Run_Report.pdf) |
| Application | [Source and installation guide](application/README.md) |
| Database | [SQLite schema](database/schema.sql) and [empty schema-v2 database](database/HireGuard_Demo.sqlite3) |

## Run locally

Enter [application](application), follow the setup guide, and run `scripts\start.cmd`. The service listens on `http://127.0.0.1:8000`. Use a local `.env` for your Gemini credentials. HireGuard creates its database automatically on first launch. The supplied database contains the same schema with no run history.

The standalone PDF was exported in an automated browser test with fixture-based synthetic data. The scenario comparison records separate live-model results.
