function keycloakRealmPath():string{
  const path=process.env.AUTH_KEYCLOAK_REALM_COOKIE_PATH??'/realms/finance-staging/';
  if(!/^\/realms\/[A-Za-z0-9._-]{1,100}\/$/.test(path)||/\/\.{1,2}\/$/.test(path))
    throw new Error('Invalid Keycloak realm cookie path');
  return path;
}

export function keycloakLogoutUrl(origin:string,publicOrigin:string,idTokenHint?:string):URL{
  // The protected profile pins the realm and both public origins.
  const endpoint=new URL(keycloakRealmPath()+'protocol/openid-connect/logout',origin);
  endpoint.searchParams.set('client_id','rag-finance-web');
  if(idTokenHint)endpoint.searchParams.set('id_token_hint',idTokenHint);
  endpoint.searchParams.set('post_logout_redirect_uri',new URL('/api/auth/callback',publicOrigin).href);
  endpoint.searchParams.set('state','logged_out');
  return endpoint;
}

export function keycloakCookieExpiry():string[]{
  const path=keycloakRealmPath();
  // Keycloak's realm cookie path can also appear without a trailing slash.
  return [path,path.slice(0,-1)].flatMap(realmPath=>
    ['KEYCLOAK_IDENTITY','KEYCLOAK_SESSION','KEYCLOAK_IDENTITY_LEGACY','KEYCLOAK_SESSION_LEGACY']
      .map(name=>name+'=; Path='+realmPath+
        '; Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT; HttpOnly; Secure'));
}
