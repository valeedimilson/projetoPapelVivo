const MY_CHARACTERS_STORAGE_KEY = 'desenhovivo_my_character_ids';

export function getMyCharacterIds(): string[] {
  try {
    const raw = localStorage.getItem(MY_CHARACTERS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((id): id is string => typeof id === 'string') : [];
  } catch {
    return [];
  }
}

export function rememberMyCharacterId(characterId: string): void {
  const existing = getMyCharacterIds();
  if (!existing.includes(characterId)) {
    const updated = [characterId, ...existing].slice(0, 100);
    localStorage.setItem(MY_CHARACTERS_STORAGE_KEY, JSON.stringify(updated));
  }
}
