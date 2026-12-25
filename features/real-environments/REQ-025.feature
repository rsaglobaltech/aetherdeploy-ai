@change:fase-3-entornos-y-versiones
Feature: La rama decide el entorno

  @REQ-025
  Scenario: Una función de la release en curso
    Given una rama feature/total creada desde release/1.4.0
    When se abre su pull request hacia release/1.4.0
    Then se despliega en un entorno feature propio

  @REQ-025
  Scenario: Un fallo que no es urgente
    Given una rama bugfix/total creada desde release/1.4.0
    When se abre su pull request hacia release/1.4.0
    Then se despliega en un entorno feature propio

  @REQ-025
  Scenario: La release reúne los cambios
    Given un pull request de feature/total hacia release/1.4.0
    When se mezcla
    Then el entorno integration de release/1.4.0 ejecuta el nuevo commit

  @REQ-025
  Scenario: Una función dirigida a main
    Given una rama feature/total o bugfix/total
    When se abre su pull request hacia main
    Then la comprobación falla y dice que debe ir a una release

  @REQ-025
  Scenario: Una rama no llega a prod
    Given una rama feature/total
    When la persona pide desplegarla en prod
    Then el sistema la rechaza y dice que prod solo admite un tag vX.Y.Z de main

  @REQ-025
  Scenario: Una versión mal escrita
    Given una rama release/nueva
    When la persona pide desplegarla en release
    Then el sistema la rechaza y muestra el formato release/X.Y.Z
