import { ALLERGENS, CITIES, DIETS } from "./words.js";

// The user's rules, written as sentences you fill in.
// Used for guests, new accounts and the profile page. Picked allergies are crossed out: they never get in.
export default function ProfileFields({ value, onChange, withAddress }) {
  const set = (name, v) => onChange({ ...value, [name]: v });
  const flip = (a) => set("allergens", value.allergens.includes(a) ? value.allergens.filter((x) => x !== a) : [...value.allergens, a]);
  const extra = value.allergens.filter((a) => !ALLERGENS[a]); // typed in chat or by the API, such as "fish"

  return (
    <div className="rules-form">
      <label className="rule"><span>Deliver in</span>
        <select value={value.city || ""} onChange={(e) => set("city", e.target.value)} required>
          <option value="" disabled>choose a city</option>
          {CITIES.map((c) => <option key={c}>{c}</option>)}
        </select>
      </label>
      {withAddress && (
        <label className="rule"><span>to</span>
          <input value={value.address || ""} maxLength={200} autoComplete="street-address" placeholder="your address" aria-label="Delivery address" required onChange={(e) => set("address", e.target.value)} />
        </label>
      )}
      <fieldset className="rule">
        <legend>I eat</legend>
        <div className="words">
          {Object.entries(DIETS).map(([id, name]) => (
            <label key={id} className="word pick"><input type="radio" name="diet" checked={value.diet === id} onChange={() => set("diet", id)} /><span>{name.toLowerCase().replace("jain", "Jain")}</span></label>
          ))}
        </div>
      </fieldset>
      <fieldset className="rule">
        <legend>Never give me</legend>
        <div className="words">
          {[...Object.keys(ALLERGENS), ...extra].map((id) => (
            <label key={id} className="word cross"><input type="checkbox" checked={value.allergens.includes(id)} onChange={() => flip(id)} /><span>{(ALLERGENS[id] || id).toLowerCase()}</span></label>
          ))}
        </div>
      </fieldset>
      <label className="rule"><span>Keep it under ₹</span>
        <input className="money" type="number" inputMode="numeric" min="1" max="1000000" placeholder="any" aria-label="Budget per order, in rupees" value={value.budget ?? ""} onChange={(e) => set("budget", e.target.value ? Number(e.target.value) : null)} />
      </label>
    </div>
  );
}
