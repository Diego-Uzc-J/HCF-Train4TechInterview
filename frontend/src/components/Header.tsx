import { Link } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";

export function Header() {
  const { user, signOut } = useAuth();
  return (
    <header className="app-header">
      <Link to="/" className="brand">
        Copiloto de Entrevistas Técnicas
      </Link>
      {user && (
        <div className="user-menu">
          <span className="user-email" title={user.email}>
            {user.email}
          </span>
          <button type="button" className="btn btn-small btn-ghost" onClick={signOut}>
            Cerrar sesión
          </button>
        </div>
      )}
    </header>
  );
}
