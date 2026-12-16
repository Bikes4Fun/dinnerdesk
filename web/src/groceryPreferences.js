// Each editor owns the revisions of the lists it actually displayed. A response
// for one list must never advance the other list's revision.
export function groceryWriter(send) {
  const fields = new Map();
  return {
    load(household, keys = ["stores", "aisles"]) {
      for (const key of keys) {
        fields.set(key, { revision: household.grocery_revisions?.[key] });
      }
    },
    save(patch) {
      const [key] = Object.keys(patch);
      const list = key === "stores" || key === "aisles";
      const field = fields.get(key) || {};
      fields.set(key, field);
      const write = async () => {
        if (fields.get(key) !== field) return;
        if (list && !field.revision) throw new Error("Reload your grocery list before editing.");
        const result = await send(list
          ? { ...patch, expected_revisions: { [key]: field.revision } }
          : patch);
        if (list) field.revision = result.grocery_revisions[key];
        return result;
      };
      // Serialize rapid typing and discard queued snapshots after a failed list edit.
      const result = (field.tail || Promise.resolve()).then(write);
      field.tail = result.catch(() => {
        if (list && fields.get(key) === field) fields.delete(key);
      });
      return result;
    },
  };
}
