import assert from 'node:assert/strict';
import test from 'node:test';
import { validateAuthFields, createStudio } from '../web/assets/studio.js';

test('auth form accepts existing usernames and email identifiers', () => {
  const password='a-long-unique-password';
  for(const username of ['voyage_explorer','  Explorer-1  ','demo+trip@example.com']){
    assert.deepEqual(validateAuthFields('register',{username,password,confirm_password:password}),{});
    assert.deepEqual(validateAuthFields('login',{username,password}),{});
  }
});
test('invalid auth form fields are identified individually', () => {
  const result=validateAuthFields('register',{username:'bad name',password:'short',confirm_password:'mismatch'});
  assert.deepEqual(Object.keys(result),['username','password','confirm_password']);
  assert.deepEqual(validateAuthFields('login',{username:'traveler',password:'short'}),{});
});
test('successful registration response needs a real session cookie', async () => {
  const original=globalThis.fetch;
  const account={id:'test-account',username:'test-user'};
  globalThis.fetch=async url=>new Response(JSON.stringify({account:url.endsWith('/session')?null:account}),{status:200});
  try{
    const studio=createStudio();
    await assert.rejects(studio.sign('register','test-user','a-long-unique-password'),/Account created, but sign-in was not completed/);
    assert.equal(studio.account,null);
  }finally{globalThis.fetch=original}
});
test('verified session enables account features', async () => {
  const original=globalThis.fetch;
  const account={id:'test-account',username:'test-user'};
  globalThis.fetch=async ()=>new Response(JSON.stringify({account}),{status:200});
  try{const studio=createStudio();assert.deepEqual(await studio.sign('login','test-user','a-long-unique-password'),account);assert.deepEqual(studio.account,account)}
  finally{globalThis.fetch=original}
});
