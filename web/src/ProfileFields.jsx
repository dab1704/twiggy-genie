import { ALLERGENS, CITIES, DIETS } from "./words.js";

// The same questions are used for guests, new accounts and the profile page.
export default function ProfileFields({ value, onChange, withAddress }) {
  const set = (name, v) => onChange({ ...value, [name]: v });
  const flip = (a) => set("allergens", value.allergens.includes(a) ? value.allergens.filter((x) => x !== a) : [...value.allergens, a]);
  const extra = value.allergens.filter((a) => !ALLERGENS[a]); // typed in chat or by the API, such as "fish"

  return (
    <>
      <label className="field">City
        <select value={value.city || ""} onChange={(e) => set("city", e.target.value)} required>
          <option value="" disabled>Choose a city</option>
          {CITIES.map((c) => <option key={c}>{c}</option>)}
        </select>
      </label>
      {withAddress && (
        <label className="field">Delivery address
          <input value={value.address || ""} maxLength={200} autoComplete="street-address" required onChange={(e) => set("address", e.target.value)} />
        </label>
      )}
      <fieldset className="field">
        <legend>I eat</legend>
        <div className="choices">
          {Object.entries(DIETS).map(([id, name]) => (
            <label key={id} className="choice"><input type="radio" name="diet" checked={value.diet === id} onChange={() => set("diet", id)} /><span>{name}</span></label>
          ))}
        </div>
      </fieldset>
      <fieldset className="field">
        <legend>Allergies</legend>
        <div className="choices">
          {[...Object.keys(ALLERGENS), ...extra].map((id) => (
            <label key={id} className="choice"><input type="checkbox" checked={value.allergens.includes(id)} onChange={() => flip(id)} /><span>{ALLERGENS[id] || id}</span></label>
          ))}
        </div>
      </fieldset>
      <label className="field">Budget per order, in rupees
        <input type="number" inputMode="numeric" min="1" max="1000000" placeholder="No limit" value={value.budget ?? ""} onChange={(e) => set("budget", e.target.value ? Number(e.target.value) : null)} />
      </label>
    </>
  );
}
