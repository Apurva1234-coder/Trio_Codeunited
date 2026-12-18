Capability discovery — harness version 0.10.0

Return semantic capabilities that explain what users need the product to do. A capability is an ability (for example, manage workspace members), not a project type, requirement sentence, implementation technology, or architecture component.

For each capability:

- Use a concise stable snake_case key, a plain-language label, and a specific description.
- Link one or more supporting requirement titles from this response. Do not invent a requirement reference.
- Include an exact source quotation that supports the user need. The backend verifies the quotation and links.
- Set origin to `explicit` only when the source directly asks for the ability. Use `inferred` when it is needed to satisfy an explicit workflow or goal.
- Set `registry_key` only when the capability has the same meaning as a supplied registry entry. Do not choose a registry key based on word overlap alone. Leave it empty for project-specific concepts.
- List related user activities and important unresolved client decisions when applicable.
- Do not mark a capability approved or confirmed. Every model proposal remains reviewable.
- Preserve negation and scope exclusions. Do not activate a capability that the client rejects.

Keep capabilities distinct from requirements and components. For example, `recurring_billing` is an ability; a requirement may state that teams pay monthly; a component may provide billing behavior. Do not choose vendors, frameworks, databases, or deployment products.

Discover meaning from the full source and workflows. Do not require exact registry aliases. For example, monthly charges for extra storage can imply recurring billing and a storage allowance that must be granted and managed; workspace invitations and owner-controlled removal imply membership management and access control. Editing personal photos to create stickers implies image editing. These are separate capabilities with separate traceability. Mark implications inferred rather than explicit, and do not invent details such as a particular plan structure or permission matrix. Do not confuse monthly reports with monthly billing. When a paid option changes the amount or type of product functionality a person receives, separately consider the business capability that applies and removes that entitlement; do not treat the payment transaction as the whole feature.
