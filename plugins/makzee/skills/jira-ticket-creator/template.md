# JIRA Ticket Description Template

Use this format when presenting ticket descriptions to the user. Adapt sections as needed — not every ticket needs every section.

---

## Required Sections

### Summary (ticket title)

Format: `[PROJECT] <Verb> <what>` or match the project's existing convention.

Examples:
- `[PROJ] Implement Customer Address CRUD API`
- `[PROJ] Connect Order History page to real API`

Keep under 70 characters. Use the title for *what*, use the description for *how*.

### Description

Start with a 1-3 sentence summary of what the ticket delivers and why.

### Endpoints / API (backend tickets)

Table format for API endpoints:

```markdown
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/resources` | List all resources |
| POST | `/api/resources` | Create a resource |
```

### Schema / Entities (if new entities are introduced)

Show the entity structure in code blocks using the project's language:

```typescript
interface Customer {
  id: string;
  name: string;
  createdAt: Date;
}
```

### Business Rules

Bullet list of key rules, constraints, and edge cases.

### Acceptance Criteria

Checklist format:

```markdown
* [ ] Criterion 1
* [ ] Criterion 2
* [ ] Criterion 3
```

### References

Link to relevant specs, Figma designs, or other tickets.

---

## Optional Sections (include when relevant)

### UI / Layout (frontend tickets)

Describe the page layout, key components, and user interactions. Link to Figma if available.

### Dependencies

Call out blocking/blocked relationships:
- "Blocked by PROJ-100 (entities must exist first)"
- "Blocks PROJ-102 (frontend needs these APIs)"

### Notes

Any additional context, warnings, or callouts for the developer:
- "Ping me before starting"
- "NEEDS REVIEW — requirements not finalized"

---

## Style Guidelines

- Use **markdown** — it renders well in JIRA
- Use **tables** for structured data (endpoints, columns, rules)
- Use **code blocks** with language tags for schema/code
- Use **bullet points** for business rules and notes
- Keep descriptions **scannable** — a developer should understand the ticket in 60 seconds
- Don't repeat information that's in the linked spec — reference it instead
- Include the spec section numbers when referencing a spec document
