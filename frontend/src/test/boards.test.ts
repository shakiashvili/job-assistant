import { expect, it } from 'vitest';
import { parseBoards } from '../components/EmployerWatchlist';

it('previews board rows, skips the header and preserves a comma in an employer label', () => {
  expect(parseBoards('provider,slug,label\r\nlever,acme,"Acme, Inc."\nashby,example,Agency', 'greenhouse'))
    .toEqual([{provider:'lever',slug:'acme',label:'Acme, Inc.'},{provider:'ashby',slug:'example',label:'Agency'}]);
});
it('keeps a pasted URL for server-side validation', () => {
  expect(parseBoards(' https://jobs.lever.co/acme/ ', 'ashby')[0].slug).toBe('https://jobs.lever.co/acme/');
  expect(parseBoards('  ', 'lever')).toEqual([]);
});
