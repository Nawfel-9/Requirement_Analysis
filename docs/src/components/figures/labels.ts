/** French labels for the figures. The build stops if a label has no translation. */
import data from '../../data/results.json';

export const labels: Record<string, string> = {
  Document: 'Document', Requirements: 'Exigences', Uses: 'Usages', 'When must it brake?': 'Quand doit-il freiner ?', 'Below 10 m from an': 'À moins de 10 m d’un', obstacle: 'obstacle',
  'Place an obstacle at 9 m.': 'Placer un obstacle à 9 m.', 'to approve, edit or reject': 'à approuver, modifier ou rejeter', 'Every answer and every test points back to a line of the document.': 'Chaque réponse et chaque test renvoient à une ligne du document.',
  'Line of the document': 'Ligne du document', 'Requirement found': 'Exigence trouvée', mistake: 'erreur', none: 'aucune', 'Two mistakes: a standard and a reference to another requirement look like new IDs.': 'Deux erreurs : une norme et un renvoi à une autre exigence ressemblent à de nouveaux numéros.',
  'Find by meaning': 'Chercher par le sens', 'Judge each one': 'Juger chacune', Answer: 'Répondre', 'The brakes act below': 'Les freins agissent sous', 'and the driver can': 'et le conducteur peut', cancel: 'annuler',
  'written only from the': 'écrit seulement à partir', 'requirements that were found': 'des exigences trouvées', 'star = the question, dots = requirements': 'étoile = question, points = exigences', 'by a language model': 'par un modèle de langage',
  'Texts with a similar meaning are placed close together, even without a common word.': 'Les textes de sens voisin sont placés près les uns des autres, même sans mot commun.',
  'every requirement': 'toutes les exigences', 'compared (now)': 'comparées (maintenant)', 'approximate index': 'index approché', '(before)': '(avant)', 'requirements in the document': 'exigences dans le document',
  low: 'faible', medium: 'moyenne', high: 'haute', 'An unrelated text': 'Un texte sans rapport', 'starts at 0.62.': 'part déjà de 0,62.', 'similarity between the question and the requirement': 'similarité entre la question et l’exigence', 'confidence shown': 'confiance affichée',
  Requirement: 'Exigence', 'Test to review': 'Test à relire', 'title, steps, expected result': 'titre, étapes, résultat attendu', approved: 'approuvé', rejected: 'rejeté', model: 'modèle', 'edited by a person': 'modifié par une personne', 'written again, version + 1': 'réécrit, version + 1',
  'Nothing is approved without a person. All tests can be exported to a CSV file.': 'Rien n’est approuvé sans une personne. Tous les tests peuvent être exportés dans un fichier CSV.',
};
// The sample document of figure 2 is in English on both sites
const sample = new Set((data.detection.ids.text as string[][]).map(([line]) => line));
const code = /^(?:[a-c]|\[?(?:REQ|FSR|HMI|DIAG|NFR|ISO|TEST)-[\d.]+(?:-\d+)?\]?|page \d|\d+ m)$/;
export const same = { test: (s: string) => sample.has(s) || code.test(s) };
export const patterns: [RegExp, string][] = [[/^(\d+)%$/, '$1 %']];
export const altFr: Record<number, string> = {
  1: 'Un document dont les exigences sont surlignées devient une liste d’exigences. Le programme s’en sert pour répondre à une question avec des sources et pour écrire un test.',
  2: 'Douze lignes d’un document d’exemple, chacune reliée à l’exigence choisie par le programme. Dix sont justes. Deux lignes qui citent une norme ou une autre exigence sont prises pour de nouvelles exigences.',
  3: 'Trois étapes. Les exigences de sens le plus proche de la question sont trouvées, un modèle de langage donne une note à chacune, puis la réponse est écrite à partir d’elles avec leurs numéros.',
  4: 'Part des bonnes exigences renvoyées, pour des documents de 200 à 4 000 exigences. La recherche actuelle reste à 100 %. L’index approché tombe sous 30 % à partir de 1 000 exigences.',
  5: 'Confiance affichée selon la similarité. Une similarité de 0, sans aucun rapport, donne déjà 0,62. Le niveau moyen commence à une similarité de 0,08 et le niveau haut à 0,59.',
  6: 'Vie d’un test. Il est écrit par un modèle ou un gabarit et attend une personne, qui l’approuve, le rejette, le modifie ou demande une autre version.',
};
