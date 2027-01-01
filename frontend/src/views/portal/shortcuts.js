const defaults = {
  admin: ['principal','warehouse','intake','week','registry','admin'],
  director: ['principal','intake','overview','registry','finance-ledger','warehouse'],
  academic: ['warehouse','intake','week','registry','attendance','forms'],
  mentor: ['registry','week','attendance','grades','library','overview'],
  teacher: ['week','attendance','grades','library','finance-payroll','payroll'],
  finance: ['finance-tuition','finance-ledger','finance-payroll','forms','payroll'],
  reception: ['intake','campaign','tool-checklist','tool-programs','tool-calculator','tool-plan'],
  editor: ['campaign','publicity','tool-programs','tool-calendar','tool-community','tool-plan'],
  store: ['warehouse','library','rooms'],
};

export function shortcuts(role, saved, catalog) {
  const byKey = new Map(catalog.filter(entry => entry.available !== false).map(entry => [entry.key, entry]));
  const keys = saved ?? defaults[role] ?? [];
  const selected = keys.map(key => byKey.get(key)).filter(Boolean);
  if (!selected.length && keys.length) {
    if (saved) return shortcuts(role, null, catalog);
    return [...byKey.values()].slice(0, 6);
  }
  return selected;
}
