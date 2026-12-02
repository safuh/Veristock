import 'package:flutter_test/flutter_test.dart';
import 'package:veristock_mobile/features/auth/models/organization.dart';

void main() {
  const platform = Organization(
    id: 'platform-id',
    kind: 'platform',
    legalName: 'Veristock',
    timezone: 'Africa/Nairobi',
  );
  const client = Organization(
    id: 'client-id',
    kind: 'client',
    legalName: 'Veristock Demo Client',
    timezone: 'Africa/Nairobi',
  );

  test('prefers a client tenant for field operations', () {
    expect(preferredFieldOrganization([platform, client])?.id, 'client-id');
  });

  test('falls back to platform organization when no client is assigned', () {
    expect(preferredFieldOrganization([platform])?.id, 'platform-id');
  });

  test('returns null when the user has no active organization', () {
    expect(preferredFieldOrganization(const []), isNull);
  });
}
