class StaffProfile {
  StaffProfile({
    required this.email,
    required this.role,
    required this.canOd,
  });

  final String email;
  final String role;
  final bool canOd;

  String get displayRole {
    if (canOd || role == 'od') return 'Owner';
    if (role == 'staff') return 'Staff';
    return role;
  }

  factory StaffProfile.fromSession({
    required String email,
    required String role,
    required bool canOd,
  }) {
    return StaffProfile(email: email, role: role, canOd: canOd);
  }
}
