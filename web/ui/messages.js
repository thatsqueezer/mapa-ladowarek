/**
 * Polish UI texts for engine codes and data enums. Pure module, no DOM.
 *
 * Codes come from web/pricing.js (REASONS, WARNINGS) and the data contracts
 * (docs/PLAN.md §4.2–4.6). An unknown code falls back to a generic text that
 * still shows the code, so a new engine code never breaks the UI.
 */

import { REASONS, WARNINGS } from '../pricing.js';

export const REASON_TEXT = Object.freeze({
  [REASONS.TARIFF_NOT_VALID]: 'taryfa nie obowiązuje w tym dniu',
  [REASONS.NO_MATCHING_RULE]: 'taryfa nie obejmuje tego punktu lub złącza',
  [REASONS.NO_ADHOC_PRICE]: 'brak ceny ad hoc w EIPA',
  [REASONS.BASE_TARIFF_UNAVAILABLE]: 'cena bazowa niedostępna na tym punkcie',
  [REASONS.ADHOC_TIME_FEE_UNINTERPRETED]: 'koszt nie obejmuje opłaty minutowej, której nie umiemy zinterpretować',
});

export const WARNING_TEXT = Object.freeze({
  [WARNINGS.ADHOC_MULTIPLE_KWH_PRICES]: 'W EIPA jest kilka cen za kWh (np. dzień/noc albo tryby) — pokazujemy zakres.',
  [WARNINGS.ADHOC_SUSPECT]: 'Cena w EIPA wygląda podejrzanie (bardzo stara albo poza typowym zakresem) — sprawdź u operatora.',
  [WARNINGS.ADHOC_LITERAL_UNINTERPRETED]: 'Cena ma w EIPA dopisek, którego nie interpretujemy — może zmieniać koszt.',
  [WARNINGS.ADHOC_LITERAL_RULE_UNKNOWN]: 'Dane odwołują się do nieznanej reguły interpretacji — cena może być niepełna.',
  [WARNINGS.ADHOC_UNKNOWN_UNIT]: 'Część cen w EIPA ma nieznaną jednostkę i została pominięta.',
  [WARNINGS.ADHOC_VARIANT_STRATEGY_APPLIED]: 'EIPA podaje dwie ceny bez opisu — przyjęliśmy niższą dla AC i wyższą dla DC.',
  [WARNINGS.ADHOC_VARIANT_FEES_AMBIGUOUS]: 'Warianty ceny mają różne opłaty czasowe — opłaty pominięte w koszcie.',
  [WARNINGS.ADHOC_OVERRIDDEN]: 'Cena ad hoc z cennika sieci (dane EIPA dla tej sieci są nieaktualne).',
  [WARNINGS.RULE_SPECIFICITY_TIE]: 'Niejednoznaczne reguły taryfy — wynik może być niepewny.',
});

export function reasonText(code) {
  if (code == null) return '';
  return REASON_TEXT[code] ?? `nieznany powód (${code})`;
}

export function warningText(code) {
  return WARNING_TEXT[code] ?? `Ostrzeżenie silnika cen: ${code}.`;
}

export const STATUS_TEXT = Object.freeze({
  free: 'wolny',
  occupied: 'zajęty',
  out_of_service: 'nieczynny',
  unknown: 'status nieznany',
});

export const CURRENT_TEXT = Object.freeze({
  AC: 'Prąd przemienny (AC)',
  DC: 'Prąd stały (DC)',
});

export const CONNECTOR_TEXT = Object.freeze({
  CCS2: 'CCS2',
  CCS1: 'CCS1',
  CHAdeMO: 'CHAdeMO',
  Type2: 'Typ 2',
  Type1: 'Typ 1',
  Tesla: 'Tesla',
  Domestic: 'gniazdo domowe',
  IEC309: 'IEC 60309',
  MCS: 'MCS',
  Other: 'inne',
});

export function connectorText(type) {
  return CONNECTOR_TEXT[type] ?? String(type ?? 'inne');
}

export const KIND_TEXT = Object.freeze({
  adhoc: 'bez umowy',
  payg: 'aplikacja, bez opłaty stałej',
  subscription: 'abonament',
  membership: 'członkostwo',
  adhoc_override: 'cennik bez umowy',
});

export function kindText(kind) {
  return KIND_TEXT[kind] ?? String(kind ?? '');
}

const FEE_KIND_TEXT = Object.freeze({ idle: 'postojowa', time: 'za czas ładowania' });

/**
 * One time fee (engine fee object) as text, e.g.
 * "postojowa 0,40 zł/min od 60. min, maks. 16,20 zł, bez opłat 21:00–07:00".
 * `formatAmountFn` formats a number with 2 decimals (injected to keep this module free of Intl).
 */
export function timeFeeText(fee, formatAmountFn) {
  const parts = [`${FEE_KIND_TEXT[fee.kind] ?? 'opłata czasowa'} ${formatAmountFn(fee.per_min)} zł/min`];
  if (fee.clock === 'charging_end') parts.push(fee.from_min > 0 ? `od ${fee.from_min}. min po zakończeniu ładowania` : 'po zakończeniu ładowania');
  else if (fee.from_min > 0) parts.push(`od ${fee.from_min}. min`);
  if (fee.to_min != null) parts.push(`do ${fee.to_min}. min`);
  if (fee.increment_min != null && fee.increment_min > 1) parts.push(`naliczana co ${fee.increment_min} min`);
  if (fee.cap_pln != null) parts.push(`maks. ${formatAmountFn(fee.cap_pln)} zł`);
  if (Array.isArray(fee.free_windows) && fee.free_windows.length > 0) {
    parts.push(`bez opłat ${fee.free_windows.map((w) => `${w.from}–${w.to}`).join(', ')}`);
  }
  return parts.join(', ');
}

export const FRESHNESS_TEXT = Object.freeze({
  fresh: null,
  stale: 'cena weryfikowana ponad 45 dni temu — może być nieaktualna',
  outdated: 'cena weryfikowana ponad 90 dni temu — nie bierze udziału w porównaniu',
});
