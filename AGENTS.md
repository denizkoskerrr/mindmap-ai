
# MindMap AI - Development Guidelines

## 1. Project Overview

MindMap AI is an adaptive learning and intelligent
recommendation platform.

Its purpose is to estimate student knowledge states,
model relationships between academic topics, predict
learning performance, and generate personalized study
plans using machine learning and optimization algorithms.

The project is also an academic and engineering portfolio
project. Code quality, reproducibility, scientific rigor,
and documentation are essential.

## 2. Project Goals

- Build a responsive web application.
- Keep the backend API ready for a future mobile client.
- Support dark and light themes.
- Use public research datasets and synthetic datasets.
- Implement and compare knowledge tracing models.
- Develop graph-based learning representations.
- Build explainable recommendation and optimization systems.
- Evaluate all models using reproducible experiments.

## 3. Technology Stack

Backend:
- Python 3.12
- FastAPI
- Pydantic
- SQLAlchemy
- PostgreSQL

Frontend:
- React
- TypeScript
- Vite

Machine Learning:
- NumPy
- Pandas
- scikit-learn
- PyTorch

Algorithms:
- NetworkX
- OR-Tools

Testing:
- Pytest
- Vitest

Code Quality:
- Ruff
- ESLint
- TypeScript strict mode

## 4. Architecture Rules

- Keep frontend and backend independent.
- Communicate through documented REST APIs.
- Keep machine learning logic separate from API routes.
- Keep optimization logic separate from recommendation logic.
- Keep knowledge graph logic in its own module.
- Use typed request and response schemas.
- Avoid circular dependencies.
- Prefer small, reusable modules.
- Use environment variables for configuration.
- Never hardcode credentials or secrets.

## 5. Machine Learning Rules

- Always establish a baseline before implementing complex models.
- Separate training, validation, and test data.
- Prevent data leakage.
- Use reproducible random seeds.
- Document feature engineering decisions.
- Report appropriate evaluation metrics.
- Compare models using the same data splits.
- Never fabricate experimental results.
- Clearly distinguish synthetic data results
  from real-world dataset results.
- Do not claim that a model is better without evidence.

## 6. Data Rules

- Document dataset sources and licenses.
- Do not commit large raw datasets.
- Do not expose personal student information.
- Keep preprocessing reproducible.
- Preserve dataset provenance.
- Validate input schemas before processing.
- Never present synthetic records as real students.

## 7. Coding Standards

- Write clean, readable, maintainable code.
- Use descriptive variable and function names.
- Add type hints to Python functions.
- Use docstrings for public functions and classes.
- Handle errors explicitly.
- Avoid unnecessary abstractions.
- Avoid duplicated logic.
- Do not introduce dependencies without justification.

## 8. Testing Requirements

- Add unit tests for important algorithms.
- Test API validation and error responses.
- Test edge cases.
- Test data preprocessing.
- Test optimization constraints.
- Run relevant tests before declaring a task complete.
- Never disable existing tests to make a build pass.

## 9. Frontend Guidelines

- Use reusable React components.
- Use TypeScript strict mode.
- Support dark and light themes.
- Follow responsive design principles.
- Keep UI state separate from API logic.
- Ensure loading, empty, and error states exist.
- Prioritize accessibility and usability.

## 10. Documentation

Every major feature should include:
- Purpose
- Technical approach
- Input and output definitions
- Relevant algorithms
- Tests
- Limitations

Update README.md when project setup or architecture changes.

Document significant technical decisions in docs/decisions/.

## 11. Codex Workflow

Before implementing a task:
1. Inspect the existing repository.
2. Read this AGENTS.md.
3. Understand the relevant modules.
4. Explain the planned changes briefly.
5. Implement only the requested scope.

After implementation:
1. Run relevant tests.
2. Check formatting and linting.
3. Explain changed files.
4. Report test results.
5. Mention unresolved issues.
6. Never claim unexecuted tests passed.

Do not rewrite unrelated files.
Do not make large architectural changes without approval.

## 12. Development Priorities

Priority order:

1. Correctness
2. Scientific validity
3. Maintainability
4. Testability
5. Performance
6. User experience

Build a reliable foundation before adding complexity.
