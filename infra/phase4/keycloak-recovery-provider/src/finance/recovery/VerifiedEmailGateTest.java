package finance.recovery;

import java.lang.reflect.Proxy;
import org.keycloak.models.UserModel;

/** Offline check against the actual pinned Keycloak UserModel interface. */
public final class VerifiedEmailGateTest {
    private static UserModel user(boolean enabled, boolean verified, String email) {
        return (UserModel) Proxy.newProxyInstance(UserModel.class.getClassLoader(),
                new Class<?>[] { UserModel.class }, (proxy, method, args) -> switch (method.getName()) {
                    case "isEnabled" -> enabled;
                    case "isEmailVerified" -> verified;
                    case "getEmail" -> email;
                    default -> throw new AssertionError(method.getName());
                });
    }

    public static void main(String[] args) {
        if (VerifiedEmailGate.eligible(null)
                || VerifiedEmailGate.eligible(user(false, true, "fixture@example.test"))
                || VerifiedEmailGate.eligible(user(true, false, "fixture@example.test"))
                || VerifiedEmailGate.eligible(user(true, true, null))
                || VerifiedEmailGate.eligible(user(true, true, " "))
                || !VerifiedEmailGate.eligible(user(true, true, "fixture@example.test"))) {
            throw new AssertionError("VERIFIED_EMAIL_GATE_POLICY");
        }
    }
}
