// Small helpers that turn data into words people read.
export const rupees = (n) => "₹" + Number(n).toLocaleString("en-IN");

export const DIETS = { veg: "Vegetarian", eggetarian: "Eggetarian", jain: "Jain", nonveg: "Everything" };
export const ALLERGENS = { peanut: "Peanut", tree_nut: "Tree nuts", dairy: "Dairy", gluten: "Gluten", egg: "Egg", soy: "Soy", shellfish: "Shellfish" };
export const CITIES = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];
export const STAGES = { PLACED: "Placed", ACCEPTED: "Accepted", PREPARING: "Cooking", OUT_FOR_DELIVERY: "On the way", DELIVERED: "Delivered", CANCELLED: "Cancelled" };

export function profileLine(me) {
  if (!me?.city) return "Set up your profile";
  const no = (me.allergens || []).map((a) => (ALLERGENS[a] || a).toLowerCase());
  return [me.city, DIETS[me.diet], no.length ? "no " + no.join(", ") : null, me.budget ? "up to " + rupees(me.budget) : null].filter(Boolean).join(", ");
}

export const time = (iso) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
