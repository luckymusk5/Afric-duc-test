import os
from datetime import time

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import BaseCommand, CommandError
from django.db import transaction

from passage.badge_security import create_badge
from passage.models import Checkpoint, ParentContact, RouteWindow, Student
from passage.serializers import _next_student_identifier


class Command(BaseCommand):
    help = 'Crée des comptes élèves, parents et badges de test, sans dupliquer les fiches existantes.'

    def add_arguments(self, parser):
        parser.add_argument('--count', type=int, default=20)
        parser.add_argument(
            '--test-database', action='store_true',
            help='Confirmation explicite que la commande cible une base de développement/test.',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if not options['test_database']:
            raise CommandError('Refus de créer des données de test sans --test-database.')
        count = options['count']
        if count < 1 or count > 100:
            raise CommandError('--count doit être compris entre 1 et 100.')
        password = os.getenv('DEMO_STUDENT_PASSWORD', '')
        if len(password) < 12:
            raise CommandError('Définissez DEMO_STUDENT_PASSWORD (12 caractères minimum) dans .env.')
        try:
            validate_password(password)
        except ValidationError as error:
            raise CommandError('DEMO_STUDENT_PASSWORD ne respecte pas la politique de mots de passe.') from error

        User = get_user_model()
        classes = ['6e A', '5e A', '4e B', '3e C']
        schools = ['École Démo Nord', 'École Démo Sud']
        entry_by_school = {}
        exit_by_school = {}
        parents = {}
        created_students = 0
        created_accounts = 0
        first_identifier = None

        for index in range(1, count + 1):
            name = f'Élève Test {index:02d}'
            school = schools[(index - 1) % len(schools)]
            class_name = classes[(index - 1) % len(classes)]
            student, was_created = Student.objects.get_or_create(
                name=name,
                school=school,
                class_name=class_name,
                defaults={'active': True},
            )
            created_students += int(was_created)

            parent_number = ((index - 1) // 4) + 1
            parent = parents.get(parent_number)
            if parent is None:
                parent, _ = ParentContact.objects.get_or_create(
                    name=f'Parent Test {parent_number:02d}',
                )
                parents[parent_number] = parent
            student.parents.add(parent)

            if student.account_id:
                account = student.account
                if account.role != User.Role.STUDENT:
                    raise CommandError(f'Le compte de {name} n’a pas le rôle élève.')
                account.set_password(password)
                account.is_active = True
                account.save(update_fields=['password', 'is_active'])
            else:
                identifier = _next_student_identifier()
                account = User.objects.create_user(
                    username=identifier,
                    password=password,
                    first_name=name,
                    role=User.Role.STUDENT,
                )
                student.account = account
                student.save(update_fields=['account'])
                created_accounts += 1
            if first_identifier is None:
                first_identifier = account.username

            if not student.badges.filter(state='active').exists():
                create_badge(student)

            if school not in entry_by_school:
                entry_by_school[school], _ = Checkpoint.objects.get_or_create(
                    school=school,
                    label='Portail entrée',
                    defaults={'kind': 'gate'},
                )
                exit_by_school[school], _ = Checkpoint.objects.get_or_create(
                    school=school,
                    label='Portail sortie',
                    defaults={'kind': 'gate'},
                )
            RouteWindow.objects.get_or_create(
                student=student,
                checkpoint=entry_by_school[school],
                direction=RouteWindow.Direction.ENTRY,
                defaults={
                    'sequence': 1,
                    'start_time': time(7, 0),
                    'end_time': time(7, 45),
                    'days': [1, 2, 3, 4, 5],
                    'active': True,
                },
            )
            RouteWindow.objects.get_or_create(
                student=student,
                checkpoint=exit_by_school[school],
                direction=RouteWindow.Direction.EXIT,
                defaults={
                    'sequence': 2,
                    'start_time': time(15, 30),
                    'end_time': time(16, 15),
                    'days': [1, 2, 3, 4, 5],
                    'active': True,
                },
            )

        self.stdout.write(self.style.SUCCESS(
            f'{count} élèves de test prêts ({created_students} fiches et '
            f'{created_accounts} comptes créés); 2 établissements, 4 classes, '
            f'{len(parents)} fiches parent, badges et fenêtres entrée/sortie.'
        ))
        self.stdout.write(f'Identifiant élève de test : {first_identifier}')
        self.stdout.write(
            'Mot de passe défini par DEMO_STUDENT_PASSWORD dans .env (non affiché).'
        )
        self.stdout.write('Ces identifiants sont réservés à la base locale de test.')
