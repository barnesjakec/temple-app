#!/usr/bin/env node
// Gets the App Store Connect API key that is stored on the Expo account, so
// GitHub needs only one secret (EXPO_TOKEN) to build and submit iOS apps.
//
//   node scripts/expo-apple-key.mjs fetch
//     Reads the account name from app.json ("owner"), finds the team API key
//     stored on that Expo account, writes it to asc-api-key.p8 and sets
//     EXPO_ASC_API_KEY_PATH, EXPO_ASC_KEY_ID, EXPO_ASC_ISSUER_ID and
//     EXPO_APPLE_TEAM_ID for the next workflow steps (through $GITHUB_ENV).
//     If eas.json has submit.production.ios.appleTeamId, only a key for that
//     Apple team is used.
//
//   node scripts/expo-apple-key.mjs upload
//     One time only: copies the key from the ASC_KEY_P8, ASC_KEY_ID,
//     ASC_ISSUER_ID and APPLE_TEAM_ID environment variables onto the Expo
//     account. Does nothing if a key with the same Key ID is already there.
//
// Needs EXPO_TOKEN. Never prints the key itself.
import fs from 'node:fs';
import path from 'node:path';

const API = process.env.EXPO_GRAPHQL_URL || 'https://api.expo.dev/graphql';
const KEY_FILE = path.resolve(process.env.ASC_KEY_FILE || 'asc-api-key.p8');

function fail(message) {
  console.log(`::error::${message}`);
  process.exit(1);
}

function mask(value) {
  if (value && process.env.GITHUB_ACTIONS) console.log(`::add-mask::${value}`);
}

async function gql(query, variables) {
  const token = process.env.EXPO_TOKEN;
  if (!token) fail('EXPO_TOKEN is not set.');
  let res;
  try {
    res = await fetch(API, {
      method: 'POST',
      headers: { 'content-type': 'application/json', authorization: `Bearer ${token}` },
      body: JSON.stringify({ query, variables }),
    });
  } catch (err) {
    fail(`Could not reach Expo: ${err.message}`);
  }
  const body = await res.json().catch(() => null);
  if (!res.ok || !body || body.errors) {
    const why = body?.errors?.map((e) => e.message).join('; ') || 'no answer';
    fail(`Expo answered HTTP ${res.status}: ${why}`);
  }
  return body.data;
}

function readJson(file) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    return {};
  }
}

const ACCOUNT_QUERY = `
  query ExpoAppleKeyAccount($name: String!) {
    account {
      byName(accountName: $name) {
        id
        appleTeamsPaginated(first: 50) {
          edges { node { id appleTeamIdentifier appleTeamName } }
        }
        appStoreConnectApiKeysPaginated(first: 50) {
          edges {
            node {
              id
              keyIdentifier
              issuerIdentifier
              createdAt
              appleTeam { appleTeamIdentifier }
            }
          }
        }
      }
    }
  }`;

async function loadAccount() {
  const owner = readJson('app.json')?.expo?.owner;
  if (!owner) fail('app.json has no "owner", so the Expo account is unknown.');
  const data = await gql(ACCOUNT_QUERY, { name: owner });
  const account = data?.account?.byName;
  if (!account) fail(`Expo account "${owner}" was not found, or EXPO_TOKEN can't open it.`);
  return {
    owner,
    id: account.id,
    teams: account.appleTeamsPaginated.edges.map((e) => e.node),
    keys: account.appStoreConnectApiKeysPaginated.edges.map((e) => e.node),
  };
}

async function fetchKey() {
  const account = await loadAccount();
  const wantedTeam = readJson('eas.json')?.submit?.production?.ios?.appleTeamId || '';

  // Team keys only: an individual key (no Issuer ID) can't make certificates
  // or provisioning profiles.
  let keys = account.keys.filter((k) => k.issuerIdentifier);
  if (wantedTeam) keys = keys.filter((k) => k.appleTeam?.appleTeamIdentifier === wantedTeam);
  keys.sort((a, b) => String(b.createdAt).localeCompare(String(a.createdAt)));
  const key = keys[0];
  if (!key) {
    fail(
      `No App Store Connect team API key is stored on the Expo account "${account.owner}"` +
        (wantedTeam ? ` for Apple team ${wantedTeam}` : '') +
        '. Add one on expo.dev under Account settings > Credentials.'
    );
  }

  let teamId = wantedTeam || key.appleTeam?.appleTeamIdentifier || '';
  if (!teamId && account.teams.length === 1) teamId = account.teams[0].appleTeamIdentifier;
  if (!teamId) {
    fail('The Apple Team ID is unknown. Add "appleTeamId" under submit.production.ios in eas.json.');
  }

  const data = await gql(
    `query ExpoAppleKeyById($id: ID!) {
       appStoreConnectApiKey { byId(id: $id) { keyIdentifier issuerIdentifier keyP8 } }
     }`,
    { id: key.id }
  );
  const full = data?.appStoreConnectApiKey?.byId;
  if (!full?.keyP8) fail('Expo did not return the key file.');

  mask(full.keyIdentifier);
  mask(full.issuerIdentifier);
  fs.writeFileSync(KEY_FILE, full.keyP8.endsWith('\n') ? full.keyP8 : `${full.keyP8}\n`, { mode: 0o600 });

  const env = {
    EXPO_ASC_API_KEY_PATH: KEY_FILE,
    EXPO_ASC_KEY_ID: full.keyIdentifier,
    EXPO_ASC_ISSUER_ID: full.issuerIdentifier,
    EXPO_APPLE_TEAM_ID: teamId,
  };
  if (process.env.GITHUB_ENV) {
    fs.appendFileSync(
      process.env.GITHUB_ENV,
      Object.entries(env).map(([k, v]) => `${k}=${v}\n`).join('')
    );
  }
  console.log(`Using the App Store Connect API key stored on the Expo account "${account.owner}".`);
}

async function uploadKey() {
  const p8 = process.env.ASC_KEY_P8 || '';
  const keyId = (process.env.ASC_KEY_ID || '').trim();
  const issuerId = (process.env.ASC_ISSUER_ID || '').trim();
  const teamId = (process.env.APPLE_TEAM_ID || '').trim();
  if (!p8.includes('PRIVATE KEY') || !keyId || !issuerId || !teamId) {
    fail('ASC_KEY_P8, ASC_KEY_ID, ASC_ISSUER_ID and APPLE_TEAM_ID must all be set to copy the key.');
  }
  mask(keyId);
  mask(issuerId);

  const account = await loadAccount();
  if (account.keys.some((k) => k.keyIdentifier === keyId)) {
    console.log(`The key is already stored on the Expo account "${account.owner}". Nothing to do.`);
    return;
  }

  let team = account.teams.find((t) => t.appleTeamIdentifier === teamId);
  if (!team) {
    const made = await gql(
      `mutation ExpoAppleKeyTeam($input: AppleTeamInput!, $accountId: ID!) {
         appleTeam { createAppleTeam(appleTeamInput: $input, accountId: $accountId) { id appleTeamIdentifier } }
       }`,
      { input: { appleTeamIdentifier: teamId }, accountId: account.id }
    );
    team = made?.appleTeam?.createAppleTeam;
    if (!team) fail('Expo did not create the Apple team record.');
  }

  const made = await gql(
    `mutation ExpoAppleKeyCreate($input: AppStoreConnectApiKeyInput!, $accountId: ID!) {
       appStoreConnectApiKey {
         createAppStoreConnectApiKey(appStoreConnectApiKeyInput: $input, accountId: $accountId) { id }
       }
     }`,
    {
      input: {
        keyP8: p8.trim() + '\n',
        keyIdentifier: keyId,
        issuerIdentifier: issuerId,
        appleTeamId: team.id,
        name: 'GitHub builds',
      },
      accountId: account.id,
    }
  );
  if (!made?.appStoreConnectApiKey?.createAppStoreConnectApiKey?.id) fail('Expo did not store the key.');
  console.log(`Copied the App Store Connect API key onto the Expo account "${account.owner}".`);
}

const mode = process.argv[2];
if (mode === 'fetch') await fetchKey();
else if (mode === 'upload') await uploadKey();
else fail('Use "fetch" or "upload".');
